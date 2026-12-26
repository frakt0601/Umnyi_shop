(function () {
  'use strict';

  var f = null;
  var data = null;

  function init() {
    f = window.US.format;
    data = window.US.data;
  }

  function esc(value) {
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function heartIcon(active) {
    return '<svg class="heart-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" ' +
      'fill="' + (active ? 'currentColor' : 'none') + '" stroke="currentColor" stroke-width="1.8" ' +
      'stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M12 20s-7-4.35-7-9a4 4 0 0 1 7-2.65A4 4 0 0 1 19 11c0 4.65-7 9-7 9Z"/></svg>';
  }

  function row(label, value) {
    return '<div><dt>' + esc(label) + '</dt><dd>' + esc(value) + '</dd></div>';
  }

  function productCard(view, options) {
    if (!f) init();
    var settings = options || {};
    var product = view.product;
    var isLive = Boolean(settings.live);

    var category = product.category ? data.CATEGORY_BY_ID[product.category] : null;
    var categoryTitle = category ? category.title : 'Товар';

    var fav = window.US.store.isFavorite(product.id);
    var ratingText = product.rating === null || product.rating === undefined
      ? '—'
      : product.rating.toFixed(1);

    var openAttr = isLive
      ? ' data-live-open="' + esc(product.id) + '"'
      : ' data-open="' + esc(product.id) + '"';
    var favLabel = fav ? 'Убрать из избранного' : 'Добавить в избранное';

    // Фото товара.
    var image = view.image || product.image || '';
    // Без фото показываем только текст.
    var media = image
      ? '<div class="card__media"><img class="card__image" src="' +
        esc(window.US.api.base + '/image?url=' + encodeURIComponent(image)) +
        '" alt="" loading="lazy"></div>'
      : '';

    return (
      '<article class="card' + (settings.recommended ? ' card--recommended' : '') + '">' +
      media +
      '<div class="card__body">' +
      '<p class="card__meta">Рейтинг: ' + esc(ratingText) + '</p>' +
      '<button type="button" class="card__title"' + openAttr + '>' +
      esc(product.title) +
      '</button>' +
      '<div class="card__foot">' +
      '<span class="card__price">' + f.price(view.minPrice) + '</span>' +
      '<button type="button" class="card__more"' + openAttr + '>Подробнее</button>' +
      '</div>' +
      '<button type="button" class="card__fav' + (fav ? ' button--active' : '') + '" data-fav="' + esc(product.id) +
      '" aria-pressed="' + (fav ? 'true' : 'false') + '" aria-label="' + favLabel + '" title="' + favLabel + '">' +
      heartIcon(fav) + '</button>' +
      '</div>' +
      '</article>'
    );
  }

  function skeletonCard() {
    return (
      '<div class="card card--skeleton" aria-hidden="true">' +
      '<span class="skeleton skeleton--xs"></span>' +
      '<span class="skeleton skeleton--lg"></span>' +
      '<span class="skeleton skeleton--sm"></span>' +
      '<span class="skeleton skeleton--xs"></span>' +
      '<span class="skeleton skeleton--row"></span>' +
      '<span class="skeleton skeleton--row"></span>' +
      '<span class="skeleton skeleton--row"></span>' +
      '<span class="skeleton skeleton--row"></span>' +
      '<span class="skeleton skeleton--button"></span>' +
      '</div>'
    );
  }

  function skeletons(count) {
    var html = '';
    for (var i = 0; i < count; i += 1) {
      html += skeletonCard();
    }
    return html;
  }

  function bindCards(container) {
    container.addEventListener('click', function (event) {
      var favButton = event.target.closest('[data-fav]');
      if (favButton) {
        window.US.store.toggle(favButton.getAttribute('data-fav'));
        return;
      }
      var openButton = event.target.closest('[data-open]');
      if (openButton) {
        window.US.router.setParam('product', openButton.getAttribute('data-open'));
        return;
      }
      // В API-карточке заголовок и кнопка открывают модалку.
      var liveOpen = event.target.closest('[data-live-open]');
      if (liveOpen && window.US.modal) {
        window.US.modal.open(liveOpen.getAttribute('data-live-open'));
      }
    });
  }

  window.US = window.US || {};
  window.US.ui = {
    esc: esc,
    heartIcon: heartIcon,
    productCard: productCard,
    skeletons: skeletons,
    bindCards: bindCards,
  };
})();
