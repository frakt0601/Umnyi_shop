(function () {
  'use strict';

  var PRIORITIES = ['Цена', 'Скорость доставки', 'Гарантия', 'Рейтинг продавца', 'Возврат'];
  var listeners = [];
  var state = null;

  function key() {
    return window.US.auth && window.US.auth.key
      ? window.US.auth.key('preferences')
      : 'umnyi-shop:preferences';
  }

  function toBudget(raw) {
    if (raw === null || raw === undefined || raw === '') return null;
    var value = Number(String(raw).replace(/\s/g, '').replace(',', '.'));
    return Number.isFinite(value) && value > 0 ? Math.round(value) : null;
  }

  function categories() {
    return window.US.data.CATEGORIES;
  }

  function defaults() {
    var user = window.US.data.CURRENT_USER || {};
    return {
      categories: (user.favoriteCategories || []).slice(),
      priorities: (user.priorities || []).slice(),
      budget: null,
    };
  }

  function normalize(raw) {
    var base = defaults();
    if (!raw || typeof raw !== 'object') return base;
    var ids = categories().map(function (category) { return category.id; });
    var cats = Array.isArray(raw.categories)
      ? raw.categories.filter(function (id) { return ids.indexOf(id) !== -1; })
      : base.categories;
    var prios = Array.isArray(raw.priorities)
      ? raw.priorities.filter(function (name) { return PRIORITIES.indexOf(name) !== -1; })
      : base.priorities;
    var budget = raw.budget !== undefined ? toBudget(raw.budget) : base.budget;
    return { categories: cats.slice(), priorities: prios.slice(), budget: budget };
  }

  function read() {
    try {
      var raw = window.localStorage.getItem(key());
      if (raw) return normalize(JSON.parse(raw));
    } catch (error) {
      console.warn('prefs: не удалось прочитать настройки', error);
    }
    return defaults();
  }

  function get() {
    if (!state) state = read();
    return state;
  }

  function save(next) {
    state = normalize(next);
    try {
      window.localStorage.setItem(key(), JSON.stringify(state));
    } catch (error) {
      console.warn('prefs: не удалось сохранить настройки', error);
    }
    listeners.forEach(function (listener) {
      try { listener(state); } catch (error) { console.error(error); }
    });
  }

  function subscribe(listener) {
    listeners.push(listener);
    return function () {
      listeners = listeners.filter(function (item) { return item !== listener; });
    };
  }

  function payload() {
    var prefs = get();
    var idToTitle = {};
    categories().forEach(function (category) { idToTitle[category.id] = category.title; });
    return {
      categories: prefs.categories.slice(),
      categoryTitles: prefs.categories.map(function (id) { return idToTitle[id] || id; }),
      priorities: prefs.priorities.slice(),
      budget: prefs.budget || null,
    };
  }

  window.US = window.US || {};
  window.US.prefs = {
    get: get,
    save: save,
    subscribe: subscribe,
    payload: payload,
    PRIORITIES: PRIORITIES,
  };
})();
