(function () {
  'use strict';

  var root = null;
  var lastFocus = null;
  var fromRouter = false;

  var LIVE_SORTS = [
    ['default', 'Как найдено'],
    ['price-asc', 'Сначала дешёвые'],
    ['price-desc', 'Сначала дорогие'],
    ['seller-rating', 'Выше рейтинг продавца'],
    ['stock', 'Больше в наличии'],
    ['rating', 'Выше рейтинг товара'],
  ];
  var DEMO_SORTS = [
    ['default', 'По рекомендации'],
    ['price-asc', 'Сначала дешёвые'],
    ['price-desc', 'Сначала дорогие'],
    ['delivery', 'Быстрее доставка'],
    ['seller-rating', 'Выше рейтинг магазина'],
  ];

  function sortControl(options) {
    return (
      '<label class="offers-sort">' +
      '<span class="offers-sort__label">Сортировка</span>' +
      '<select class="offers-sort__select" data-offer-sort aria-label="Сортировка предложений">' +
      options.map(function (option) {
        return '<option value="' + option[0] + '">' + option[1] + '</option>';
      }).join('') +
      '</select></label>'
    );
  }

  function findProduct(id) {
    var list = window.US.data.CATALOG;
    for (var i = 0; i < list.length; i += 1) {
      if (list[i].id === id) return list[i];
    }
    return null;
  }

  function buildLiveHtml(product) {
    var f = window.US.format;
    var esc = window.US.ui.esc;
    var cheapestPrice = Math.min.apply(null, product.offers.map(function (offer) { return Number(offer.price) || Infinity; }));
    var cheapestIndex = -1;
    product.offers.forEach(function (offer, index) {
      if (cheapestIndex === -1 && Number(offer.price) === cheapestPrice) cheapestIndex = index;
    });

    var rows = product.offers
      .map(function (offer, index) {
        var shopHtml = offer.productUrl
          ? '<a class="offers__shop-link" href="' + esc(offer.productUrl) + '"' +
            ' target="_blank" rel="noopener noreferrer">' + esc(offer.shop) + '</a>'
          : '<span>' + esc(offer.shop) + '</span>';

        var ratingHtml = offer.rating > 0
          ? '<small>рейтинг ' + offer.rating.toFixed(1) +
            (offer.reviewsCount > 0 ? ' · ' + f.number(offer.reviewsCount) + ' отзывов' : '') +
            '</small>'
          : '';

        // Подписываем предложения без отзывов.
        if (!offer.reviewsCount) {
          ratingHtml = '<small class="offers__no-reviews">нет отзывов</small>';
        }

        var goHtml = offer.productUrl
          ? '<a class="offers__go" href="' + esc(offer.productUrl) + '"' +
            ' target="_blank" rel="noopener noreferrer">Перейти</a>'
          : '<span class="offers__unknown">нет ссылки</span>';

        var sellerText = offer.sellerName ? offer.sellerName : 'Не указан';
        if (Number(offer.sellerRating) > 0) sellerText += ' · рейтинг ' + Number(offer.sellerRating).toFixed(1);
        var hasStock = offer.stockCount !== null && offer.stockCount !== undefined && offer.stockCount !== '';
        var stockText = !hasStock
          ? 'Не указано'
          : (Number(offer.stockCount) <= 0 ? 'Нет в наличии' : 'В наличии: ' + f.number(Number(offer.stockCount)) + ' шт');
        var warrantyText = offer.warranty || 'Не указана';
        var returnText = offer.returnPolicy || 'Не указан';
        var isCheapest = index === cheapestIndex;

        return (
          '<div class="offers__row' + (isCheapest ? ' offers__row--best' : '') + '"' +
          ' data-offer-row data-index="' + index + '"' +
          ' data-price="' + esc(offer.price) + '"' +
          ' data-seller-rating="' + esc(Number(offer.sellerRating) || 0) + '"' +
          ' data-stock="' + esc(hasStock ? Number(offer.stockCount) : -1) + '"' +
          ' data-rating="' + esc(Number(offer.rating) || 0) + '">' +
          '<span class="offers__shop">' + shopHtml + ratingHtml + '</span>' +
          '<span>' + f.price(offer.price) + '</span>' +
          '<span>' + goHtml + '</span>' +
          '<span class="offers__total">' + f.price(offer.price) +
          (isCheapest ? '<small class="offers__badge">лучшая цена</small>' : '') +
          '</span>' +
          '<dl class="offers__facts">' +
          '<div><dt>Продавец</dt><dd>' + esc(sellerText) + '</dd></div>' +
          '<div><dt>Наличие</dt><dd>' + esc(stockText) + '</dd></div>' +
          '<div><dt>Гарантия</dt><dd>' + esc(warrantyText) + '</dd></div>' +
          '<div><dt>Возврат</dt><dd>' + esc(returnText) + '</dd></div>' +
          '</dl>' +
          '</div>'
        );
      })
      .join('');

    var bestOffer = product.offers[cheapestIndex] || product.offers[0];
    var bestUrl = bestOffer && bestOffer.productUrl;
    var actions = bestUrl
      ? '<a class="button button--primary" href="' + esc(bestUrl) +
        '" target="_blank" rel="noopener noreferrer">Перейти в магазин</a>'
      : '<button type="button" class="button" disabled>Перейти в магазин</button>';

    return (
      '<div class="modal__dialog" role="dialog" aria-modal="true" aria-label="' + esc(product.title) + '">' +
      '<button type="button" class="modal__close" aria-label="Закрыть">×</button>' +
      '<div class="product-modal">' +
      '<p class="product-modal__eyebrow">Найдено в магазинах</p>' +
      '<h2 class="product-modal__title">' + esc(product.title) + '</h2>' +
      '<p class="product-modal__brand">' + product.offers.length + ' ' +
      f.plural(product.offers.length, 'предложение', 'предложения', 'предложений') + ' · ' +
      product.shops + ' ' + f.plural(product.shops, 'магазин', 'магазина', 'магазинов') + '</p>' +
      '<dl class="product-modal__stats">' +
      '<div><dt>Магазинов</dt><dd>' + product.shops + '</dd></div>' +
      '<div><dt>Минимальная цена</dt><dd>' + f.price(product.minPrice) + '</dd></div>' +
      '<div><dt>' + (product.rating ? 'Рейтинг' : 'Предложений') + '</dt><dd>' +
      (product.rating ? product.rating.toFixed(1) : product.offers.length) + '</dd></div>' +
      '</dl>' +
      '<h3 class="product-modal__subtitle">Предложения магазинов</h3>' +
      sortControl(LIVE_SORTS) +
      '<div class="offers" data-offer-rows>' +
      '<div class="offers__row offers__row--head">' +
      '<span>Магазин</span><span>Цена</span><span>Ссылка</span><span>Итого</span>' +
      '</div>' + rows + '</div>' +
      '<div class="product-modal__actions">' +
      '<button type="button" class="button button--primary" data-fav="' + esc(product.id) + '"></button>' +
      actions + '</div>' +
      '</div>' +
      '</div>'
    );
  }

  function offersHtml(view) {
    var f = window.US.format;
    var rows = view.offers
      .map(function (item, index) {
        var stockText = item.offer.inStock ? 'В наличии' : 'Нет в наличии';
        var warrantyText = item.offer.warrantyMonths ? item.offer.warrantyMonths + ' мес.' : 'Не указана';
        var returnText = item.offer.returnPolicy || (item.offer.returnDays ? item.offer.returnDays + ' дн.' : 'Не указан');
        return (
          '<div class="offers__row' + (item.isBest ? ' offers__row--best' : '') + '"' +
          ' data-offer-row data-index="' + index + '"' +
          ' data-price="' + esc(Number(item.total) || 0) + '"' +
          ' data-seller-rating="' + esc(Number(item.shop.rating) || 0) + '"' +
          ' data-stock="' + (item.offer.inStock ? 1 : 0) + '"' +
          ' data-delivery="' + esc(Number(item.offer.deliveryDays) || 0) + '">' +
          '<span class="offers__shop">' + window.US.ui.esc(item.shop.name) +
          '<small>рейтинг ' + item.shop.rating.toFixed(1) + ' · ' +
          f.number(item.shop.reviews) + ' отзывов</small></span>' +
          '<span>' + f.price(item.offer.price) + '</span>' +
          '<span>' + f.delivery(item.offer.deliveryCost) +
          '<small>' + f.days(item.offer.deliveryDays) + '</small></span>' +
          '<span class="offers__total">' + f.price(item.total) +
          (item.isBest ? '<small class="offers__badge">лучший вариант</small>' : '') +
          '</span>' +
          '<dl class="offers__facts">' +
          '<div><dt>Продавец</dt><dd>' + window.US.ui.esc(item.shop.name) + '</dd></div>' +
          '<div><dt>Наличие</dt><dd>' + stockText + '</dd></div>' +
          '<div><dt>Гарантия</dt><dd>' + window.US.ui.esc(warrantyText) + '</dd></div>' +
          '<div><dt>Возврат</dt><dd>' + window.US.ui.esc(returnText) + '</dd></div>' +
          '</dl>' +
          '</div>'
        );
      })
      .join('');

    return (
      '<div class="offers" data-offer-rows>' +
      '<div class="offers__row offers__row--head">' +
      '<span>Магазин</span><span>Цена</span><span>Доставка</span><span>Итого</span>' +
      '</div>' + rows + '</div>'
    );
  }

  function buildHtml(product, view) {
    var f = window.US.format;
    var data = window.US.data;
    var category = data.CATEGORY_BY_ID[product.category];
    var best = view.bestOffer;

    return (
      '<div class="modal__dialog" role="dialog" aria-modal="true" aria-label="' +
      window.US.ui.esc(product.title) + '">' +
      '<button type="button" class="modal__close" aria-label="Закрыть">×</button>' +
      '<div class="product-modal">' +
      '<p class="product-modal__eyebrow">' + window.US.ui.esc(category.title) + '</p>' +
      '<h2 class="product-modal__title">' + window.US.ui.esc(product.title) + '</h2>' +
      '<p class="product-modal__brand">Бренд: ' + window.US.ui.esc(product.brand) +
      ' · рейтинг ' + product.rating.toFixed(1) +
      ' · ' + f.number(product.reviews) + ' отзывов</p>' +
      '<ul class="product-modal__specs">' +
      product.specs.map(function (spec) {
        return '<li>' + window.US.ui.esc(spec) + '</li>';
      }).join('') +
      '</ul>' +
      '<dl class="product-modal__stats">' +
      '<div><dt>Магазинов</dt><dd>' + product.offers.length + '</dd></div>' +
      '<div><dt>Минимальная цена</dt><dd>' + f.price(view.minPrice) + '</dd></div>' +
      '<div><dt>Быстрая доставка</dt><dd>' + f.days(view.fastestDelivery) + '</dd></div>' +
      '</dl>' +
      '<h3 class="product-modal__subtitle">Предложения магазинов</h3>' +
      sortControl(DEMO_SORTS) +
      offersHtml(view) +
      '<div class="recommendation">' +
      '<span class="recommendation__label">Рекомендация системы</span>' +
      '<p class="recommendation__text">' +
      window.US.ui.esc(window.US.products.buildRecommendation(view)) + '</p>' +
      '</div>' +
      '<div class="product-modal__actions">' +
      '<button type="button" class="button button--primary" data-fav="' +
      window.US.ui.esc(product.id) + '"></button>' +
      '<button type="button" class="button" disabled>Перейти в магазин</button>' +
      '</div>' +
      '</div>' +
      '</div>'
    );
  }

  function requestClose() {
    if (fromRouter) window.US.router.setParam('product', null);
    else close();
  }

  function onKeyDown(event) {
    if (event.key === 'Escape') requestClose();
  }

  function onOverlayClick(event) {
    if (event.target === root) requestClose();
  }

  function onModalClick(event) {
    var favButton = event.target.closest('[data-fav]');
    if (favButton) window.US.store.toggle(favButton.getAttribute('data-fav'));
  }

  function applyOfferSort(mode) {
    var container = root && root.querySelector('[data-offer-rows]');
    if (!container) return;
    var rows = Array.prototype.slice.call(container.querySelectorAll('[data-offer-row]'));
    var modes = {
      'default': ['index', 1],
      'price-asc': ['price', 1],
      'price-desc': ['price', -1],
      'seller-rating': ['seller-rating', -1],
      'stock': ['stock', -1],
      'rating': ['rating', -1],
      'delivery': ['delivery', 1],
    };
    var spec = modes[mode] || modes['default'];
    rows.sort(function (a, b) {
      var av = parseFloat(a.getAttribute('data-' + spec[0]));
      var bv = parseFloat(b.getAttribute('data-' + spec[0]));
      if (!isFinite(av)) av = -Infinity;
      if (!isFinite(bv)) bv = -Infinity;
      if (av === bv) {
        return (parseInt(a.getAttribute('data-index'), 10) || 0) - (parseInt(b.getAttribute('data-index'), 10) || 0);
      }
      return (av - bv) * spec[1];
    });
    rows.forEach(function (row) { container.appendChild(row); });
  }

  function show(html) {
    close();

    lastFocus = document.activeElement;
    root = document.createElement('div');
    root.className = 'modal';
    root.setAttribute('role', 'presentation');
    root.innerHTML = html;
    document.body.appendChild(root);
    document.body.classList.add('is-locked');

    var closeButton = root.querySelector('.modal__close');
    if (closeButton) {
      closeButton.addEventListener('click', requestClose);
      closeButton.focus();
    }
    root.addEventListener('click', onOverlayClick);
    root.addEventListener('click', onModalClick);
    var sortSelect = root.querySelector('[data-offer-sort]');
    if (sortSelect) {
      sortSelect.addEventListener('change', function () { applyOfferSort(sortSelect.value); });
    }
    document.addEventListener('keydown', onKeyDown);
    window.US.store.notify();
  }

  function open(id, options) {
    fromRouter = Boolean(options && options.fromRouter);

    var catalogProduct = findProduct(id);
    if (catalogProduct) {
      var view = window.US.products.toProductView(catalogProduct);
      show(buildHtml(catalogProduct, view));
      return;
    }

    var liveProduct = window.US.live ? window.US.live.get(id) : null;
    if (liveProduct) {
      show(buildLiveHtml(liveProduct));
    }
  }

  function close() {
    if (!root) {
      return;
    }
    root.removeEventListener('click', onOverlayClick);
    root.removeEventListener('click', onModalClick);
    document.removeEventListener('keydown', onKeyDown);
    if (root.parentNode) root.parentNode.removeChild(root);
    root = null;
    fromRouter = false;
    document.body.classList.remove('is-locked');
    if (lastFocus && typeof lastFocus.focus === 'function') {
      lastFocus.focus();
      lastFocus = null;
    }
  }

  window.US = window.US || {};
  window.US.modal = {
    open: open,
    close: close,
    isOpen: function () { return root !== null; },
  };
})();
