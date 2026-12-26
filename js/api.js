(function () {
  'use strict';

  var API_BASE = (function () {
    if (window.US_API_BASE) return window.US_API_BASE;
    if (location.protocol === 'file:') return 'http://127.0.0.1:8000';
    // При статическом сервере :4180 API работает на :8000.
    if (location.port === '4180') return 'http://127.0.0.1:8000';
    return location.origin;
  })();

  // Отдельные таймауты для БД, парсеров и LLM.
  var TIMEOUTS = {
    quick: 30000,
    searchDb: 4000,
    searchLive: 120000,
    products: 150000,
    legacySmart: 120000,
    smart: 240000,
    offers: 240000,
  };

  // Общая обработка JSON, ошибок и таймаутов.
  function request(path, options) {
    var settings = options || {};
    var controller = new AbortController();
    var timeout = window.setTimeout(function () {
      controller.abort();
    }, settings.timeout || TIMEOUTS.quick);
    var init = { method: settings.method || 'GET', signal: controller.signal };
    if (settings.body !== undefined) {
      init.headers = { 'Content-Type': 'application/json' };
      init.body = JSON.stringify(settings.body);
    }
    return fetch(API_BASE + path, init)
      .then(function (response) {
        if (!response.ok) throw new Error('API вернул ' + response.status);
        return response.json();
      })
      .finally(function () {
        window.clearTimeout(timeout);
      });
  }

  function buildSearchPath(query, options) {
    var params = new URLSearchParams();
    params.set('query', query);
    params.set('force_parse', options.forceParse ? 'true' : 'false');
    params.set('limit', String(options.limit || 5));
    return '/search?' + params.toString();
  }

  function search(query, options) {
    var settings = options || {};
    return request(buildSearchPath(query, settings), {
      timeout: settings.timeout || (settings.forceParse ? TIMEOUTS.searchLive : TIMEOUTS.searchDb),
    });
  }

  function isAbort(error) {
    return error && (error.name === 'AbortError' || error.code === 20);
  }

  function products(query, options) {
    var settings = options || {};
    var params = new URLSearchParams();
    params.set('query', query);
    params.set('limit', String(settings.limit || 5));
    params.set('auto_parse', settings.autoParse === false ? 'false' : 'true');
    if (settings.category) params.set('category', settings.category);
    if (settings.subcategory) params.set('subcategory', settings.subcategory);
    if (settings.sort) params.set('sort', settings.sort);
    return request('/products?' + params.toString(), {
      timeout: settings.timeout || TIMEOUTS.products,
    });
  }

  function catalog(page, limit, options) {
    var settings = options || {};
    var params = new URLSearchParams();
    params.set('page', String(page || 1));
    params.set('limit', String(limit || 12));
    if (settings.category) params.set('category', settings.category);
    if (settings.subcategory) params.set('subcategory', settings.subcategory);
    if (settings.sort) params.set('sort', settings.sort);
    if (settings.ids) params.set('ids', settings.ids);
    return request('/catalog?' + params.toString(), {
      timeout: settings.timeout || TIMEOUTS.quick,
    });
  }

  function smartLegacy(query, history, options) {
    var settings = options || {};
    return request('/smart', {
      method: 'POST',
      body: {
        query: query,
        history: history || [],
        search_query: settings.searchQuery || '',
        models: settings.models || [],
      },
      timeout: settings.timeout || TIMEOUTS.legacySmart,
    });
  }

  function smart(query, history, options) {
    var settings = options || {};
    return request('/agent/smart', {
      method: 'POST',
      body: {
        query: query,
        history: history || [],
        search_query: settings.searchQuery || '',
        models: settings.models || [],
        preferences: settings.preferences || null,
        recent_queries: settings.recentQueries || [],
      },
      timeout: settings.timeout || TIMEOUTS.smart,
    }).catch(function () {
      return smartLegacy(query, history, settings);
    });
  }

  function smartQuery(query) {
    return request('/smart/query', {
      method: 'POST',
      body: { query: query },
      timeout: TIMEOUTS.quick,
    });
  }

  function offers(models, options) {
    var settings = options || {};
    return request('/offers', {
      method: 'POST',
      body: { models: models, limit: settings.limit || 8, query: settings.query || '' },
      timeout: settings.timeout || TIMEOUTS.offers,
    });
  }

  window.US = window.US || {};
  window.US.api = {
    base: API_BASE,
    search: search,
    products: products,
    catalog: catalog,
    smart: smart,
    smartQuery: smartQuery,
    offers: offers,
    isAbort: isAbort,
  };
})();
