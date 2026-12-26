(function () {
  'use strict';

  var products = {};
  var order = [];

  function set(items) {
    // Отслеживание изменений цен в избранном.
    if (window.US.store && window.US.store.updatePrices) window.US.store.updatePrices(items || []);
    products = {};
    order = [];
    (items || []).forEach(function (item) {
      products[item.id] = item;
      order.push(item.id);
    });
  }

  function get(id) {
    var savedList = window.US.store && window.US.store.saved ? window.US.store.saved() : [];
    var saved = savedList.find(function (product) { return product.id === id; });
    return saved || products[id] || null;
  }

  function list() {
    return order.map(function (id) { return products[id]; });
  }

  function count() {
    return order.length;
  }

  function guessCategory(title) {
    var text = String(title || '').toLowerCase();
    if (/наушник|колонк|саундбар|аудио|airpods/.test(text)) return 'audio';
    if (/чайник|пылесос|мультивар|кофемаш|утюг|микроволнов|тостер|кофемолк/.test(text)) return 'appliances';
    if (/куртк|пуховик|кроссовк|ботинк|джинс|худи|одежд|размер/.test(text)) return 'clothing';
    return 'electronics';
  }

  // Преобразование товара API для карточки.
  function cardView(product) {
    var offers = product.offers || [];
    var shops = product.shopNames || [];
    if (!shops.length) {
      offers.forEach(function (offer) {
        if (shops.indexOf(offer.shop) === -1) shops.push(offer.shop);
      });
    }

    var rating = product.rating || null;
    var reviews = product.reviewsTotal || 0;
    if (!rating) {
      offers.forEach(function (offer) {
        if (offer.rating > 0) rating = offer.rating;
      });
    }
    if (!reviews) {
      reviews = offers.reduce(function (sum, offer) {
        return sum + (offer.reviewsCount || 0);
      }, 0);
    }

    return {
      product: {
        id: product.id,
        title: product.title,
        category: product.category || guessCategory(product.title),
        specs: shops,
        rating: rating,
        reviews: reviews,
      },
      minPrice: product.minPrice,
      image: product.image || '',
      offerCount: offers.length,
      fastestDelivery: null,
      bestOffer: { offer: { deliveryCost: null, deliveryDays: null }, shop: { name: shops[0] } },
      score: 0,
    };
  }

  window.US = window.US || {};
  window.US.live = {
    set: set,
    get: get,
    list: list,
    count: count,
    cardView: cardView,
  };
})();
