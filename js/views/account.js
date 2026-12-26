(function () {
  'use strict';

  var TABS = [
    { path: '/account', label: 'Профиль' },
    { path: '/account/preferences', label: 'Предпочтения' },
    { path: '/account/favorites', label: 'Избранное' },
    { path: '/account/history', label: 'История запросов' },
  ];

  var PRIORITIES = ['Цена', 'Скорость доставки', 'Гарантия', 'Рейтинг продавца', 'Возврат'];
  var unsubscribeFavorites = null;

  function esc(value) {
    return window.US.ui.esc(value);
  }

  function tabsHtml(activePath) {
    var count = window.US.store.count();
    return TABS.map(function (tab) {
      var active = tab.path === activePath;
      var badge = '';
      if (tab.path === '/account/favorites' && count > 0) {
        badge = '<span class="header__badge">' + count + '</span>';
      }
      return (
        '<a class="account__tab' + (active ? ' account__tab--active' : '') + '" href="#' + tab.path + '">' +
        esc(tab.label) + badge + '</a>'
      );
    }).join('');
  }

  function profileHtml() {
    var user = window.US.data.CURRENT_USER;
    var prefs = window.US.prefs ? window.US.prefs.get() : { categories: [], priorities: [], budget: null };
    var categoryTitles = (prefs.categories || []).map(function (id) {
      var category = window.US.data.CATEGORY_BY_ID[id];
      return category ? category.title : id;
    });
    var budgetText = prefs.budget ? 'до ' + window.US.format.price(prefs.budget) : 'Не указан';
    var prioritiesText = prefs.priorities && prefs.priorities.length ? prefs.priorities.join(', ') : 'Не выбраны';
    var categoriesText = categoryTitles.length ? categoryTitles.join(', ') : 'Не выбраны';
    return (
      '<section class="panel">' +
      '<h2 class="panel__title">Профиль</h2>' +
      '<p class="panel__lead">Данные профиля используются для персонализации рекомендаций.</p>' +
      '<dl class="fields">' +
      '<div class="fields__row"><dt>Имя</dt><dd>' + esc(user.name) + '</dd></div>' +
      '<div class="fields__row"><dt>Электронная почта</dt><dd>' + esc(user.email) + '</dd></div>' +
      '<div class="fields__row"><dt>Регион доставки</dt><dd>' + esc(user.region) + '</dd></div>' +
      '<div class="fields__row"><dt>Дата регистрации</dt><dd>' + esc(user.memberSince) + '</dd></div>' +
      '<div class="fields__row"><dt>Бюджет на покупку</dt><dd>' + esc(budgetText) + '</dd></div>' +
      '<div class="fields__row"><dt>Приоритеты</dt><dd>' + esc(prioritiesText) + '</dd></div>' +
      '<div class="fields__row"><dt>Интересующие категории</dt><dd>' + esc(categoriesText) + '</dd></div>' +
      '</dl>' +
      '<div class="panel__actions">' +
      '<a href="#/account/preferences" class="button button--primary">Настроить предпочтения</a>' +
      '<a href="#/account/favorites" class="button">Перейти в избранное</a>' +
      '<button class="button" type="button" data-logout>Выйти</button>' +
      '</div>' +
      '</section>'
    );
  }

  function chip(value, label, active, attribute) {
    return (
      '<button type="button" class="chip' + (active ? ' chip--active' : '') + '" ' + attribute +
      '="' + esc(value) + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + esc(label) + '</button>'
    );
  }

  function preferencesHtml() {
    var prefs = window.US.prefs ? window.US.prefs.get() : { categories: [], priorities: [], budget: null };
    var categories = window.US.data.CATEGORIES.map(function (category) {
      var active = prefs.categories.indexOf(category.id) !== -1;
      return chip(category.id, category.title, active, 'data-pref-category');
    });
    var priorities = PRIORITIES.map(function (priority) {
      return chip(priority, priority, prefs.priorities.indexOf(priority) !== -1, 'data-pref-priority');
    });

    return (
      '<section class="panel">' +
      '<h2 class="panel__title">Предпочтения</h2>' +
      '<div class="preference">' +
      '<span class="preference__label">Интересующие категории</span>' +
      '<div class="chips">' + categories.join('') + '</div>' +
      '</div>' +
      '<div class="preference">' +
      '<span class="preference__label">Что важнее при выборе</span>' +
      '<div class="chips">' + priorities.join('') + '</div>' +
      '</div>' +
      '<div class="preference">' +
      '<label class="preference__label" for="pref-budget">Бюджет на покупку, ₽</label>' +
      '<input class="preference__input" id="pref-budget" type="number" min="1" step="100" inputmode="numeric" ' +
      'autocomplete="off" data-pref-budget placeholder="Например, 50000" value="' + esc(prefs.budget || '') + '">' +
      '<span class="preference__hint">Подскажем варианты до этой суммы, если в запросе не указан другой бюджет.</span>' +
      '</div>' +
      '<div class="panel__actions">' +
      '<button type="button" class="button button--primary" data-save>Сохранить настройки</button>' +
      '<span class="panel__saved" data-saved hidden>Сохранено</span>' +
      '</div>' +
      '</section>'
    );
  }

  function favoritesEmptyHtml() {
    return (
      '<div class="empty empty--compact">' +
      '<h3 class="empty__title">Пока пусто</h3>' +
      '<p class="empty__text">Нажмите на сердечко в карточке товара — он появится здесь ' +
      'и будет доступен с любой страницы.</p>' +
      '<a href="#/search" class="button button--primary">Перейти в каталог</a>' +
      '</div>'
    );
  }

  function favoritesHtml() {
    var ids = window.US.store.ids();
    var content = ids.length
      ? '<div class="grid grid--narrow" data-favorites-list>' +
        '<p class="card__meta">Загружаем избранное…</p></div>'
      : favoritesEmptyHtml();
    return (
      '<section class="panel">' +
      '<h2 class="panel__title">Избранное</h2>' +
      '<p class="panel__lead">Отмеченные товары сохраняются в этом браузере. Цены проверяются при заходе и каждые 5 минут, пока вкладка открыта — изменения появятся под колокольчиком.</p>' +
      content +
      '</section>'
    );
  }

  var favoritesToken = 0;

  function loadFavorites() {
    var ids = window.US.store.ids();
    if (!ids.length || !window.US.api) return;
    var token = (favoritesToken += 1);
    window.US.api.catalog(1, 50, { ids: ids.join(',') })
      .then(function (data) {
        if (token !== favoritesToken) return;
        var list = document.querySelector('[data-favorites-list]');
        if (!list) return;
        var items = data.items || [];
        if (!items.length) {
          list.innerHTML = '<p class="card__meta">Товары из избранного не найдены в каталоге.</p>';
          return;
        }
        window.US.live.set(items);
        list.innerHTML = items.map(function (product) {
          return window.US.ui.productCard(window.US.live.cardView(product), { live: true });
        }).join('');
      })
      .catch(function () {
        if (token !== favoritesToken) return;
        var list = document.querySelector('[data-favorites-list]');
        if (list) list.innerHTML = '<p class="card__meta">Не удалось загрузить избранное — API недоступен.</p>';
      });
  }

  function historyHtml() {
    var chats = window.US.chats && window.US.chats.list ? window.US.chats.list() : [];
    var f = window.US.format;
    var rows = chats.map(function (chat) {
      var when = chat.updatedAt || chat.createdAt;
      var date = when
        ? new Date(when).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
        : '—';
      var questions = (chat.messages || []).filter(function (message) { return message.role === 'user'; }).length;
      return (
        '<div class="history__row">' +
        '<span class="history__date">' + esc(date) + '</span>' +
        '<span class="history__query">' + esc(chat.query || chat.title || 'Без запроса') + '</span>' +
        '<span>' + questions + ' ' + f.plural(questions, 'вопрос', 'вопроса', 'вопросов') + '</span>' +
        '<a class="history__repeat" href="#/chat?id=' + encodeURIComponent(chat.id) + '">Открыть</a>' +
        '</div>'
      );
    }).join('');

    if (!rows) {
      return (
        '<section class="panel">' +
        '<h2 class="panel__title">История запросов</h2>' +
        '<div class="empty empty--compact">' +
        '<h3 class="empty__title">Пока пусто</h3>' +
        '<p class="empty__text">Здесь появятся ваши диалоги с помощником. Задайте первый вопрос — он сохранится в этом браузере.</p>' +
        '<a href="#/chat" class="button button--primary">Задать вопрос</a>' +
        '</div>' +
        '</section>'
      );
    }

    return (
      '<section class="panel">' +
      '<h2 class="panel__title">История запросов</h2>' +
      '<p class="panel__lead">Ваши диалоги с помощником. Они используются для персонализации следующих рекомендаций.</p>' +
      '<div class="history">' +
      '<div class="history__row history__row--head">' +
      '<span>Дата</span><span>Запрос</span><span>Вопросов</span><span></span>' +
      '</div>' + rows + '</div>' +
      '</section>'
    );
  }

  function sectionFor(path) {
    if (path === '/account/preferences') return 'preferences';
    if (path === '/account/favorites') return 'favorites';
    if (path === '/account/history') return 'history';
    return 'profile';
  }

  function contentHtml(section) {
    if (section === 'preferences') return preferencesHtml();
    if (section === 'favorites') return favoritesHtml();
    if (section === 'history') return historyHtml();
    return profileHtml();
  }

  function render(params, path) {
    var user = window.US.data.CURRENT_USER;
    var section = sectionFor(path);
    if (!user && section !== 'favorites') return window.US.auth.loginPage();

    var header = '';
    if (user) {
      header =
        '<header class="account__header">' +
        '<span class="account__avatar" aria-hidden="true">' + esc(user.name.charAt(0)) + '</span>' +
        '<div><h1 class="account__title">' + esc(user.name) + '</h1>' +
        '<p class="account__subtitle">' + esc(user.email) + ' · ' + esc(user.region) +
        ' · с ' + esc(user.memberSince) + '</p></div>' +
        '</header>';
    }

    var html =
      '<div class="account container">' +
      '<nav class="breadcrumbs" aria-label="Навигационная цепочка">' +
      '<a href="#/">Главная</a><span aria-hidden="true">/</span><span>Личный кабинет</span></nav>' +
      header +
      '<div class="account__layout">' +
      '<nav class="account__tabs" aria-label="Разделы личного кабинета">' + tabsHtml(path) + '</nav>' +
      '<div class="account__content" data-account-content>' + contentHtml(section) + '</div>' +
      '</div>' +
      '</div>';

    window.US.layout.main().innerHTML = html;
    document.title = 'Умный Шопинг — личный кабинет';
    window.scrollTo(0, 0);
    bind(section);

    var logout = window.US.layout.main().querySelector('[data-logout]');
    if (logout) logout.onclick = window.US.auth.logout;

    if (section === 'favorites') {
      loadFavorites();
      if (!unsubscribeFavorites) {
        unsubscribeFavorites = window.US.store.subscribe(function () {
          var content = document.querySelector('[data-account-content]');
          if (content) content.innerHTML = favoritesHtml();
          var tabs = document.querySelector('.account__tabs');
          if (tabs) tabs.innerHTML = tabsHtml('/account/favorites');
          loadFavorites();
        });
      }
    }
  }

  function bind(section) {
    var main = window.US.layout.main();

    if (main.__accountHandler) {
      main.removeEventListener('click', main.__accountHandler);
    }

    var handler = function (event) {
      var chipNode = event.target.closest('[data-pref-category], [data-pref-priority]');
      if (chipNode) {
        var active = chipNode.classList.toggle('chip--active');
        chipNode.setAttribute('aria-pressed', active ? 'true' : 'false');
        return;
      }

      var liveOpen = event.target.closest('[data-live-open]');
      if (liveOpen) {
        window.US.modal.open(liveOpen.getAttribute('data-live-open'));
        return;
      }

      if (event.target.closest('[data-save]')) {
        if (window.US.prefs) {
          var chosenCategories = [];
          var chosenPriorities = [];
          Array.prototype.forEach.call(document.querySelectorAll('[data-pref-category].chip--active'), function (node) {
            chosenCategories.push(node.getAttribute('data-pref-category'));
          });
          Array.prototype.forEach.call(document.querySelectorAll('[data-pref-priority].chip--active'), function (node) {
            chosenPriorities.push(node.getAttribute('data-pref-priority'));
          });
          var budgetInput = document.querySelector('[data-pref-budget]');
          var rawBudget = budgetInput ? budgetInput.value.trim() : '';
          if (rawBudget) {
            var budgetNumber = Number(rawBudget.replace(/\s/g, '').replace(',', '.'));
            if (!isFinite(budgetNumber) || budgetNumber <= 0) {
              budgetInput.focus();
              budgetInput.setCustomValidity('Введите положительную сумму');
              budgetInput.reportValidity();
              return;
            }
          }
          if (budgetInput) budgetInput.setCustomValidity('');
          window.US.prefs.save({ categories: chosenCategories, priorities: chosenPriorities, budget: rawBudget || null });
        }
        var saved = document.querySelector('[data-saved]');
        if (saved) {
          saved.hidden = false;
          window.setTimeout(function () { saved.hidden = true; }, 2500);
        }
      }
    };

    main.__accountHandler = handler;
    main.addEventListener('click', handler);

  }

  function destroy() {
    favoritesToken += 1;
    var main = window.US.layout.main();
    if (main && main.__accountHandler) {
      main.removeEventListener('click', main.__accountHandler);
      main.__accountHandler = null;
    }
    if (unsubscribeFavorites) {
      unsubscribeFavorites();
      unsubscribeFavorites = null;
    }
  }

  window.US = window.US || {};
  window.US.views = window.US.views || {};
  window.US.views.account = {
    render: render,
    destroy: destroy,
  };
})();
