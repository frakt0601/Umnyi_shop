(function () {
  'use strict';

  var SORT_OPTIONS = [
    { value: 'relevance', label: 'По популярности' },
    { value: 'price-asc', label: 'Сначала дешёвые' },
    { value: 'price-desc', label: 'Сначала дорогие' },
    { value: 'rating', label: 'Высокий рейтинг' },
    { value: 'reviews', label: 'Больше отзывов' },
  ];
  var SORTS = SORT_OPTIONS.map(function (option) { return option.value; });

  var state = null;
  var observer = null;
  var handlers = null;
  var liveToken = 0;

  function normalizeSort(value) {
    return SORTS.indexOf(value) === -1 ? 'relevance' : value;
  }

  function readFilters(params) {
    return {
      query: params.get('q') || '',
      category: params.get('category') || null,
      subcategory: params.get('subcategory') || null,
      sort: normalizeSort(params.get('sort')),
    };
  }

  function chipsHtml(activeCategory) {
    var categories = window.US.data.CATEGORIES;
    var all = '<button type="button" class="chip' + (activeCategory ? '' : ' chip--active') +
      '" data-category="">Все категории</button>';
    var rest = categories.map(function (category) {
      return (
        '<button type="button" class="chip' +
        (activeCategory === category.id ? ' chip--active' : '') +
        '" data-category="' + category.id + '">' +
        window.US.ui.esc(category.title) + '</button>'
      );
    });
    return all + rest.join('');
  }

  function shellHtml(filters) {
    var esc = window.US.ui.esc;
    var options = SORT_OPTIONS.map(function (option) {
      return (
        '<option value="' + option.value + '"' +
        (option.value === filters.sort ? ' selected' : '') + '>' +
        option.label + '</option>'
      );
    }).join('');

    return (
      '<div class="search-page container">' +
      '<nav class="breadcrumbs" aria-label="Навигационная цепочка">' +
      '<a href="#/">Главная</a><span aria-hidden="true">/</span><span>Каталог</span></nav>' +
      '<div class="search-page__head">' +
      '<h1 class="search-page__title">' +
      (filters.query ? 'Результаты по запросу «' + esc(filters.query) + '»' : 'Каталог товаров') +
      '</h1>' +
      '<p class="search-page__summary" id="catalog-summary">Загружаем предложения…</p>' +
      '</div>' +
      '<div class="search-page__bar">' +
      '<form class="search" role="search" data-page-search>' +
      '<input class="search__input" type="search" value="' + esc(filters.query) + '"' +
      ' placeholder="Уточнить запрос" aria-label="Поисковый запрос">' +
      '<button class="search__submit" type="submit">Найти</button>' +
      '</form>' +
      '<div class="search-page__controls">' +
      '<div class="filters">' + chipsHtml(filters.category) + '</div>' + '<div class="filters filters--sub" id="subcat-chips" hidden></div>' +
      '<label class="sort"><span class="sort__label">Сортировка</span>' +
      '<select class="sort__select" data-sort>' + options + '</select></label>' +
      '</div>' +
      '</div>' +
      '<div id="catalog-body"></div>' +
      '<div class="catalog__footer" id="catalog-footer"></div>' +
      '</div>'
    );
  }

  function paintSummary() {
    var node = document.getElementById('catalog-summary');
    if (!node || !state) return;
    if (state.status === 'loading' && state.dbItems.length === 0) {
      node.textContent = 'Загружаем предложения…';
      return;
    }
    if (state.dbLoading && state.dbItems.length === 0) {
      node.textContent = state.filters.query
        ? 'Такого товара нет в базе — парсеры собирают данные из магазинов. Это занимает до минуты.'
        : 'Загружаем сохранённые товары…';
      return;
    }
    var total = state.dbTotal || state.dbItems.length;
    node.textContent = state.dbLoading
      ? 'Загружаем сохранённые товары…'
      : 'Найдено ' + total + ' ' + window.US.format.plural(total, 'товар', 'товара', 'товаров');
  }

  function paintBody() {
    var node = document.getElementById('catalog-body');
    if (!node || !state) return;
    var ui = window.US.ui;

    if (state.status === 'error' && state.items.length === 0) {
      node.innerHTML =
        '<div class="catalog__failure" role="alert">' +
        '<p class="catalog__failure-text">Не удалось загрузить товары.</p>' +
        '<button type="button" class="button" data-retry>Повторить</button>' +
        '</div>';
      return;
    }

    if (state.status === 'ready' && !state.dbLoading && state.dbItems.length === 0) {
      node.innerHTML =
        '<div class="empty">' +
        '<h2 class="empty__title">Ничего не нашлось</h2>' +
        '<p class="empty__text">Попробуйте изменить формулировку или снять фильтр категории. ' +
        'Например: «наушники с шумоподавлением» или «кофемашина до 35 000».</p>' +
        '<div class="empty__actions">' +
        '<button type="button" class="button" data-reset>Сбросить фильтры</button>' +
        '<a href="#/" class="button button--primary">На главную</a>' +
        '</div>' +
        '</div>';
      return;
    }

    var html = state.dbItems.map(liveCard).join('');

    if (state.dbLoading && state.dbItems.length === 0) {
      html += ui.skeletons(8);
    }

    node.innerHTML =
      '<div class="grid" aria-busy="' + (state.dbLoading ? 'true' : 'false') + '">' +
      html + '</div>';
  }

  function paintFooter() {
    var node = document.getElementById('catalog-footer');
    if (!node || !state) return;

    if (state.dbItems.length === 0) {
      node.innerHTML = '';
      return;
    }

    var total = state.dbTotal || state.dbItems.length;
    node.innerHTML =
      '<p class="catalog__end" role="status">Показано ' + state.dbItems.length + ' из ' + total + '</p>' +
      (state.dbHasMore
        ? '<div class="catalog__more-wrap"><button type="button" class="button" data-db-more' +
          (state.dbLoading ? ' disabled' : '') + '>' +
          (state.dbLoading ? 'Загружаем…' : 'Показать ещё') + '</button></div>'
        : '');
  }

  function paintSubcats() {
    var node = document.getElementById('subcat-chips');
    if (!node || !state) return;
    var list = state.subcategories || [];
    if (!state.filters.category || !list.length) {
      node.innerHTML = '';
      node.hidden = true;
      return;
    }
    var esc = window.US.ui.esc;
    node.hidden = false;
    node.innerHTML =
      '<button type="button" class="chip' + (!state.filters.subcategory ? ' chip--active' : '') +
      '" data-subcategory="">Все подкатегории</button>' +
      list.map(function (name) {
        return '<button type="button" class="chip' +
          (state.filters.subcategory === name ? ' chip--active' : '') +
          '" data-subcategory="' + esc(name) + '">' + esc(name) + '</button>';
      }).join('');
  }

  function paint() {
    paintSubcats();
    paintSummary();
    paintBody();
    paintFooter();
    window.US.store.notify();
  }

  function liveCard(product) {
    return window.US.ui.productCard(window.US.live.cardView(product), { live: true });
  }

  function loadDb(query) {
    if (!window.US.api) return;

    var token = (liveToken += 1);
    var options = {
      category: state.filters.category || '',
      subcategory: state.filters.subcategory || '',
      sort: state.filters.sort,
    };
    var request = query && query.length >= 2
      ? window.US.api.products(query, options)
      : window.US.api.catalog(1, 50, options);

    if (state) {
      state.dbLoading = true;
      paintSummary();
    }

    request
      .then(function (data) {
        if (!state || token !== liveToken) return;
        state.dbItems = data.items || [];
        state.subcategories = data.subcategories || [];
        state.dbTotal = data.total || state.dbItems.length;
        state.dbHasMore = !!data.hasMore;
        state.dbPage = 1;
        state.dbLoading = false;
        window.US.live.set(state.dbItems);
        paint();
      })
      .catch(function (error) {
        if (!state || token !== liveToken) return;
        if (!window.US.api.isAbort(error)) {
          console.info('[catalog] API недоступен, показываем демо-каталог:', error.message);
        }
        state.dbItems = [];
        state.dbLoading = false;
        paint();
      });
  }

  function loadMoreDb() {
    if (!state || state.dbLoading || !state.dbHasMore) return;
    if (state.filters.query) return;  // Поиск уже вернул полный список.
    var token = liveToken;
    state.dbLoading = true;
    paint();
    var options = {
      category: state.filters.category || '',
      subcategory: state.filters.subcategory || '',
      sort: state.filters.sort,
    };
    window.US.api.catalog(state.dbPage + 1, 50, options)
      .then(function (data) {
        if (!state || token !== liveToken) return;
        state.dbPage += 1;
        state.dbItems = state.dbItems.concat(data.items || []);
        state.dbTotal = data.total || state.dbItems.length;
        state.dbHasMore = !!data.hasMore;
        state.dbLoading = false;
        window.US.live.set(state.dbItems);
        paint();
      })
      .catch(function () {
        if (!state || token !== liveToken) return;
        state.dbLoading = false;
        paint();
      });
  }

  function loadFirst() {
    state.page = 0;
    state.items = [];
    state.total = 0;
    state.hasMore = false;
    state.status = 'ready';
    state.requestId += 1;
    paint();
  }

  function updateHash(mutator) {
    var route = window.US.router.parse();
    var params = new URLSearchParams(route.params.toString());
    mutator(params);
    window.US.router.navigate('/search', params);
  }

  function bind() {
    var main = window.US.layout.main();

    var onSubmit = function (event) {
      if (!event.target.matches('[data-page-search]')) return;
      event.preventDefault();
      var value = (event.target.querySelector('.search__input').value || '').trim();
      updateHash(function (params) {
        if (value) params.set('q', value);
        else params.delete('q');
        params.delete('product');
      });
    };

    var onChange = function (event) {
      if (!event.target.matches('[data-sort]')) return;
      var value = event.target.value;
      updateHash(function (params) { params.set('sort', value); });
    };

    var onClick = function (event) {
      var categoryButton = event.target.closest('[data-category]');
      if (categoryButton) {
        var category = categoryButton.getAttribute('data-category');
        updateHash(function (params) {
          if (category) params.set('category', category);
          else params.delete('category');
          params.delete('subcategory');
          params.delete('product');
        });
        return;
      }

      var subButton = event.target.closest('[data-subcategory]');
      if (subButton) {
        var subcategory = subButton.getAttribute('data-subcategory');
        updateHash(function (params) {
          if (subcategory) params.set('subcategory', subcategory);
          else params.delete('subcategory');
          params.delete('product');
        });
        return;
      }

      if (event.target.closest('[data-db-more]')) {
        loadMoreDb();
        return;
      }

      if (event.target.closest('[data-more]')) {
        loadMore();
        return;
      }

      if (event.target.closest('[data-retry]')) {
        if (state.dbItems.length === 0) {
          loadFirst();
        } else {
          state.status = 'ready';
          loadMore();
        }
        return;
      }

      if (event.target.closest('[data-reset]')) {
        window.US.router.navigate('/search', new URLSearchParams());
        return;
      }

      var liveOpen = event.target.closest('[data-live-open]');
      if (liveOpen) {
        window.US.modal.open(liveOpen.getAttribute('data-live-open'));
      }
    };

    main.addEventListener('submit', onSubmit);
    main.addEventListener('change', onChange);
    main.addEventListener('click', onClick);
    handlers = { main: main, onSubmit: onSubmit, onChange: onChange, onClick: onClick };
  }

  function render(params) {
    var filters = readFilters(params);
    state = {
      filters: filters,
      subcategories: [],
      dbTotal: 0,
      dbHasMore: false,
      dbPage: 1,
      page: 0,
      items: [],
      dbItems: [],
      total: 0,
      status: 'loading',
      hasMore: false,
      requestId: 0,
    };

    window.US.layout.main().innerHTML = shellHtml(filters);
    document.title = filters.query
      ? 'Умный Шопинг — ' + filters.query
      : 'Умный Шопинг — каталог товаров';

    window.scrollTo(0, 0);
    bind();
    loadFirst();
    loadDb(filters.query);

    if (params.get('product')) window.US.modal.open(params.get('product'), { fromRouter: true });
  }

  function onParams(params) {
    var id = params.get('product');
    if (id) window.US.modal.open(id, { fromRouter: true });
    else window.US.modal.close();
  }

  function destroy() {
    if (state) state.requestId += 1;
    liveToken += 1;
    if (observer) {
      observer.disconnect();
      observer = null;
    }
    if (handlers) {
      handlers.main.removeEventListener('submit', handlers.onSubmit);
      handlers.main.removeEventListener('change', handlers.onChange);
      handlers.main.removeEventListener('click', handlers.onClick);
      handlers = null;
    }
    window.US.modal.close();
    state = null;
  }

  window.US = window.US || {};
  window.US.views = window.US.views || {};
  window.US.views.search = {
    render: render,
    onParams: onParams,
    destroy: destroy,
  };
})();
