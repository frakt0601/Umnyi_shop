(function () {
  'use strict';

  var STORAGE_KEY;
  var listeners = [];
  var ids = [];
  var saved = {};
  var checking = false;

  function init() {
    STORAGE_KEY = window.US.auth.key('favorites');
    ids = read();
    try {
      saved = JSON.parse(localStorage.getItem(STORAGE_KEY + ':items')) || {};
    } catch (error) {
      console.warn('store: не удалось прочитать сохранённые товары', error);
      saved = {};
    }
  }

  function read() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      var parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter(function (item) { return typeof item === 'string'; }) : [];
    } catch (error) {
      console.warn('store: не удалось прочитать избранное', error);
      return [];
    }
  }

  function save() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(ids));
      window.localStorage.setItem(STORAGE_KEY + ':items', JSON.stringify(saved));
    } catch (error) {
      console.warn('store: не удалось сохранить избранное', error);
    }
  }

  function count() {
    return ids.length;
  }

  function isFavorite(id) {
    return ids.indexOf(id) !== -1;
  }

  function toggle(id) {
    var index = ids.indexOf(id);
    var live = window.US.live.get(id);
    var item = live || window.US.data.CATALOG.find(function (p) { return p.id === id; });
    if (index === -1) {
      ids.push(id);
      if (item) saved[id] = live || catalogPrice(item);
      if (item) window.US.notifications.add('Добавлено в избранное', item.title);
    } else {
      ids.splice(index, 1);
      delete saved[id];
    }
    save();
    notify();
  }

  function catalogPrice(product) {
    return {
      id: product.id,
      title: product.title,
      catalog: true,
      minPrice: window.US.products.toProductView(product).minPrice,
    };
  }

  function liveFavorites() {
    return ids.map(function (id) { return saved[id]; }).filter(function (item) {
      return item && !item.catalog;
    });
  }

  function updatePrices(items) {
    var changed = false;
    var pricesChanged = false;
    items.forEach(function (item) {
      var previous = saved[item.id];
      var current = Math.round(item.minPrice);
      if (!isFavorite(item.id) || !Number.isFinite(current) || current <= 0) return;
      var old = previous && Math.round(previous.minPrice);
      if (old > 0 && Number.isFinite(old) && current !== old) {
        var price = window.US.format.price;
        window.US.notifications.add(current < old ? 'Цена снизилась' : 'Цена выросла',
          item.title + ' · ' + price(old) + ' → ' + price(current));
        pricesChanged = true;
      }
      saved[item.id] = item;
      changed = true;
    });
    if (changed) save();
    if (pricesChanged) notify();
  }

  async function checkPrices() {
    if (checking || document.hidden || !ids.length) return;
    updatePrices(window.US.data.CATALOG.filter(function (item) {
      return isFavorite(item.id);
    }).map(catalogPrice));
    if (!window.US.api.base) return;
    checking = true;
    try {
      for (var item of liveFavorites()) {
        if (document.hidden) break;
        if (saved[item.id] !== item) continue;
        try {
          var result = await window.US.api.products(item.title, { autoParse: false, timeout: 8000 });
          var match = result.items.find(function (row) { return row.id === item.id; });
          if (match && saved[item.id] === item) updatePrices([match]);
        } catch (error) {
          if (error instanceof TypeError || window.US.api.isAbort(error)) break;
        }
      }
    } finally {
      checking = false;
    }
  }

  function watchPrices() {
    checkPrices();
    window.setInterval(checkPrices, 300000);
    document.addEventListener('visibilitychange', checkPrices);
    window.addEventListener('storage', function (event) {
      if (event.key === STORAGE_KEY || event.key === STORAGE_KEY + ':items') {
        init();
        notify();
      }
    });
  }

  function updateBadges() {
    var badges = document.querySelectorAll('[data-fav-count]');
    for (var i = 0; i < badges.length; i += 1) {
      badges[i].textContent = String(ids.length);
      badges[i].hidden = ids.length === 0;
    }
  }

  function refreshButtons() {
    var buttons = document.querySelectorAll('[data-fav]');
    for (var i = 0; i < buttons.length; i += 1) {
      var id = buttons[i].getAttribute('data-fav');
      var active = isFavorite(id);
      var label = active ? 'Убрать из избранного' : 'Добавить в избранное';
      if (window.US.ui && window.US.ui.heartIcon) buttons[i].innerHTML = window.US.ui.heartIcon(active);
      buttons[i].classList.toggle('button--active', active);
      buttons[i].setAttribute('aria-pressed', active ? 'true' : 'false');
      buttons[i].setAttribute('aria-label', label);
      buttons[i].setAttribute('title', label);
    }
  }

  function notify() {
    updateBadges();
    refreshButtons();
    listeners.forEach(function (listener) {
      try {
        listener(ids);
      } catch (error) {
        console.error(error);
      }
    });
  }

  function subscribe(listener) {
    listeners.push(listener);
    return function () {
      listeners = listeners.filter(function (item) { return item !== listener; });
    };
  }

  window.US = window.US || {};
  window.US.store = {
    init: init,
    updatePrices: updatePrices,
    saved: liveFavorites,
    watchPrices: watchPrices,
    count: count,
    ids: function () { return ids.slice(); },
    isFavorite: isFavorite,
    toggle: toggle,
    subscribe: subscribe,
    notify: notify,
  };
})();
