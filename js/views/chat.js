(function () {
  'use strict';

  var current = null;
  var threadEl = null;

  function esc(value) {
    return window.US.ui.esc(value);
  }

  function api() {
    return window.US.api;
  }

  function chats() {
    return window.US.chats;
  }

  // История чатов

  function formatDate(timestamp) {
    var date = new Date(timestamp || Date.now());
    var today = new Date();
    var sameDay = date.toDateString() === today.toDateString();
    if (sameDay) {
      return date.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
    }
    return date.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
  }

  function sidebarHtml() {
    var items = chats().list();
    var activeId = current ? current.id : '';

    if (!items.length) {
      return (
        '<aside class="chat-side">' +
        '<button type="button" class="chat-side__new" data-new-chat>Новый чат</button>' +
        '<p class="chat-side__empty">История появится после первого вопроса.</p>' +
        '</aside>'
      );
    }

    var list = items.map(function (chat) {
      return (
        '<div class="chat-side__item' + (chat.id === activeId ? ' is-active' : '') + '">' +
        '<a class="chat-side__link" href="#/chat?id=' + encodeURIComponent(chat.id) + '" ' +
        'data-chat-open="' + esc(chat.id) + '">' +
        '<span class="chat-side__title">' + esc(chat.title) + '</span>' +
        '<span class="chat-side__date">' + formatDate(chat.updatedAt) + '</span>' +
        '</a>' +
        '<button type="button" class="chat-side__remove" data-chat-remove="' + esc(chat.id) + '" ' +
        'aria-label="Удалить чат" title="Удалить">×</button>' +
        '</div>'
      );
    }).join('');

    return (
      '<aside class="chat-side">' +
      '<button type="button" class="chat-side__new" data-new-chat>Новый чат</button>' +
      '<div class="chat-side__list">' + list + '</div>' +
      '</aside>'
    );
  }

  function bindSidebar(root) {
    root.querySelectorAll('[data-new-chat]').forEach(function (button) {
      button.addEventListener('click', function () {
        current = null;
        window.US.router.navigate('/chat');
        render(new URLSearchParams());
      });
    });

    root.querySelectorAll('[data-chat-remove]').forEach(function (button) {
      button.addEventListener('click', function (event) {
        event.preventDefault();
        event.stopPropagation();
        var id = button.getAttribute('data-chat-remove');
        chats().remove(id);
        if (current && current.id === id) {
          current = null;
          window.US.router.navigate('/chat');
          render(new URLSearchParams());
        } else {
          refreshSidebar();
        }
      });
    });
  }

  function refreshSidebar() {
    var side = document.querySelector('.chat-side');
    if (!side) return;
    var wrapper = document.createElement('div');
    wrapper.innerHTML = sidebarHtml();
    side.replaceWith(wrapper.firstElementChild);
    bindSidebar(document);
  }

  // Таблицы ответа

  function specKeys(devices) {
    var keys = [];
    devices.forEach(function (device) {
      device.specs.forEach(function (spec) {
        if (keys.indexOf(spec.key) === -1) keys.push(spec.key);
      });
    });
    return keys;
  }

  function specValue(device, key) {
    for (var i = 0; i < device.specs.length; i += 1) {
      if (device.specs[i].key === key) return device.specs[i].value;
    }
    return '—';
  }

  function isMetaDisclaimer(sentence) {
    var low = String(sentence || '').toLowerCase().replace(/ё/g, 'е');
    if (/nanoreview|nano\s*review|нано\s*ревью/.test(low)) return true;
    if (!/характеристик|bluetooth|автономност/.test(low)) return false;
    if (low.indexOf('уточн') !== -1 || low.indexOf('максимально точн') !== -1 || low.indexOf('точный набор') !== -1) return true;
    if (low.indexOf('данн') !== -1 && low.indexOf('нет') !== -1) return true;
    return /нет данных|данных нет|нет точных|неизвест|недоступ|отсутств|не указан|не указывает|не сообщает|не раскрыва|не привед/.test(low);
  }

  function cleanAgentText(value) {
    return String(value || '')
      .replace(/([.!?…])\s+/g, '$1\u0001')
      .replace(/\n+/g, '\u0001')
      .split('\u0001')
      .map(function (sentence) { return sentence.trim(); })
      .filter(function (sentence) { return sentence && !isMetaDisclaimer(sentence); })
      .join(' ')
      .trim();
  }

  function isEmptySpecValue(value) {
    var low = String(value || '').toLowerCase().replace(/ё/g, 'е').replace(/^[\s.,;:]+|[\s.,;:]+$/g, '');
    if (!low || /^(—|-|нет|н\/д|nanoreview|наноревью)$/.test(low)) return true;
    return /уточняется|уточнить|нет данных|данных нет|неизвест|не указан|nanoreview|наноревью/.test(low);
  }

  function hasSourceMention(value) {
    return /nanoreview|nano\s*review|нано\s*ревью/i.test(String(value || ''));
  }

  function isEmptyFullSpecValue(value) {
    var low = String(value || '').toLowerCase().replace(/ё/g, 'е').replace(/^[\s.,;:—–-]+|[\s.,;:—–-]+$/g, '');
    return /^(уточняется|уточнить|нет данных|данных нет|неизвестно|не указано|не указан|не указана|н\/д|нет)$/.test(low);
  }

  // Удаляем кэш ответов после изменения промпта.
  function cleanAgentAnswer(answer) {
    if (!answer || typeof answer !== 'object') return false;
    var changed = false;
    var originalSummary = String(answer.summary || '').trim();
    ['summary', 'best', 'where', 'clarify'].forEach(function (field) {
      if (typeof answer[field] !== 'string') return;
      var before = answer[field];
      var after = cleanAgentText(before);
      if (after !== before) { answer[field] = after; changed = true; }
    });
    if (originalSummary && !answer.summary) {
      answer.summary = 'Сравниваем подходящие модели по доступным характеристикам.';
      changed = true;
    }
    (answer.devices || []).forEach(function (device) {
      if (!device || typeof device !== 'object') return;
      if (Array.isArray(device.pros)) {
        var nextPros = [];
        device.pros.forEach(function (item) {
          var cleaned = cleanAgentText(item);
          if (cleaned && !isEmptySpecValue(cleaned)) nextPros.push(cleaned);
        });
        if (nextPros.length !== device.pros.length || nextPros.some(function (v, i) { return v !== device.pros[i]; })) {
          changed = true;
        }
        device.pros = nextPros;
      }
      if (Array.isArray(device.specs)) {
        var nextSpecs = [];
        device.specs.forEach(function (spec) {
          if (!spec || typeof spec !== 'object') return;
          var key = cleanAgentText(spec.key);
          var value = cleanAgentText(spec.value);
          if (!key || !value || isEmptySpecValue(value)) { changed = true; return; }
          if (key !== spec.key || value !== spec.value) {
            spec.key = key;
            spec.value = value;
            changed = true;
          }
          nextSpecs.push(spec);
        });
        if (nextSpecs.length !== device.specs.length) changed = true;
        device.specs = nextSpecs;
      }
      if (Array.isArray(device.fullSpecs)) {
        var nextGroups = [];
        var fullChanged = false;
        device.fullSpecs.forEach(function (group) {
          if (!group || typeof group !== 'object' || hasSourceMention(group.group)) { fullChanged = true; return; }
          var nextItems = [];
          (group.items || []).forEach(function (item) {
            if (!item || typeof item !== 'object') { fullChanged = true; return; }
            var key = String(item.key || '').trim();
            var value = String(item.value || '').trim();
            if (!key || !value || hasSourceMention(key) || hasSourceMention(value) || isEmptyFullSpecValue(value)) {
              fullChanged = true;
              return;
            }
            nextItems.push(item);
          });
          if (nextItems.length !== (group.items || []).length) fullChanged = true;
          if (!nextItems.length) { fullChanged = true; return; }
          if (nextItems.length !== (group.items || []).length) group.items = nextItems;
          nextGroups.push(group);
        });
        if (fullChanged) {
          device.fullSpecs = nextGroups;
          changed = true;
        }
      }
    });
    return changed;
  }

  function comparisonTable(devices, prices, offersState) {
    if (!devices.length) return '';
    var keys = specKeys(devices);
    var priceMap = prices || {};

    var head =
      '<thead><tr><th>Характеристика</th>' +
      devices.map(function (device) {
        return '<th>' + esc(device.name) + '</th>';
      }).join('') +
      '</tr></thead>';

    var prosRow =
      '<tr><th>Плюсы</th>' +
      devices.map(function (device) {
        var pros = device.pros || [];
        return '<td class="chat-table__pros">' +
          (pros.length ? esc(pros.join(' · ')) : '—') + '</td>';
      }).join('') +
      '</tr>';

    var rows = keys.map(function (key) {
      if (key === 'Цена' || key === 'цена') return '';
      return (
        '<tr><th>' + esc(key) + '</th>' +
        devices.map(function (device) {
          return '<td>' + esc(specValue(device, key)) + '</td>';
        }).join('') +
        '</tr>'
      );
    }).join('');

    var priceRow =
      '<tr class="chat-table__price-row"><th>Стоимость</th>' +
      devices.map(function (device) {
        var best = priceMap[device.name];
        if (best) {
          return '<td class="chat-table__price">от ' + window.US.format.price(best.price) +
            '<span class="chat-table__sub">' + esc(best.shop || '') + '</span></td>';
        }
        return '<td class="chat-table__price chat-table__price--empty">' +
          (offersState === 'done' ? 'не найдено' : 'ищем…') + '</td>';
      }).join('') +
      '</tr>';

    return (
      '<div class="chat__table-wrap">' +
      '<table class="chat-table">' + head +
      '<tbody>' + prosRow + rows + priceRow + '</tbody></table>' +
      '</div>'
    );
  }

  function fullSpecsHtml(devices) {
    var blocks = devices.filter(function (device) {
      return device.fullSpecs && device.fullSpecs.length;
    }).map(function (device) {
      var groups = device.fullSpecs;
      var sections = groups.map(function (group) {
        var rows = (group.items || []).map(function (item) {
          return '<tr><th>' + esc(item.key) + '</th><td>' + esc(item.value) + '</td></tr>';
        }).join('');
        return '<section class="chat-full__group">' +
          '<h5 class="chat-full__group-title">' + esc(group.group || '') + '</h5>' +
          '<div class="chat__table-wrap">' +
          '<table class="chat-table chat-full__table"><tbody>' + rows + '</tbody></table>' +
          '</div></section>';
      }).join('');
      return '<section class="chat-full">' +
        '<h4 class="chat-full__title">' + esc(device.name) + '</h4>' +
        sections + '</section>';
    }).join('');

    return '<div class="chat-full">' + blocks + '</div>';
  }

  function onThreadClick(event) {
    var tab = event.target.closest ? event.target.closest('[data-chat-tab]') : null;
    if (!tab) return;
    var wrap = tab.closest('.chat__message');
    if (!wrap) return;
    var name = tab.getAttribute('data-chat-tab');
    Array.prototype.forEach.call(wrap.querySelectorAll('[data-chat-tab]'), function (item) {
      var active = item.getAttribute('data-chat-tab') === name;
      item.classList.toggle('chat-tab--active', active);
      item.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    Array.prototype.forEach.call(wrap.querySelectorAll('[data-chat-panel]'), function (panel) {
      panel.hidden = panel.getAttribute('data-chat-panel') !== name;
    });
  }

  function offerRows(items) {
    return items.map(function (item) {
      var reviews = item.reviewsCount > 0
        ? (item.rating ? item.rating.toFixed(1) + ' · ' + item.reviewsCount : String(item.reviewsCount)) + ' отзывов'
        : 'нет отзывов';
      var link = item.productUrl
        ? '<a class="chat-table__link" href="' + esc(item.productUrl) + '" target="_blank" rel="noopener">Перейти</a>'
        : '—';
      var seller = item.sellerName || 'не указан';
      if (Number(item.sellerRating) > 0) seller += ' (' + Number(item.sellerRating).toFixed(1) + ')';
      var stock = item.stockCount === null || item.stockCount === undefined || item.stockCount === ''
        ? 'наличие не указано'
        : (Number(item.stockCount) <= 0
          ? 'нет в наличии'
          : 'в наличии ' + window.US.format.number(Number(item.stockCount)) + ' шт');
      var terms = 'Продавец: ' + seller + ' · ' + stock + ' · ' +
        (item.warranty ? 'Гарантия: ' + item.warranty : 'Гарантия не указана') + ' · ' +
        (item.returnPolicy ? 'Возврат: ' + item.returnPolicy : 'Возврат не указан');

      return (
        '<tr>' +
        '<td>' + esc(item.shop) + '<span class="chat-table__sub">' + esc(reviews) + '</span>' +
        '<span class="chat-table__sub chat-table__terms">' + esc(terms) + '</span></td>' +
        '<td class="chat-table__price">' + window.US.format.price(item.price) + '</td>' +
        '<td>' + link + '</td>' +
        '</tr>'
      );
    }).join('');
  }

  function modelTable(items) {
    return (
      '<div class="chat__table-wrap">' +
      '<table class="chat-table chat-table--offers">' +
      '<thead><tr><th>Магазин</th><th>Цена</th><th>Ссылка</th></tr></thead>' +
      '<tbody>' + offerRows(items) + '</tbody></table>' +
      '</div>'
    );
  }

  function offersWord(count) {
    var mod10 = count % 10;
    var mod100 = count % 100;
    if (mod10 === 1 && mod100 !== 11) return 'предложение';
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'предложения';
    return 'предложений';
  }

  function offersHtml(result) {
    var groups = (result && result.groups) || [];

    if (groups.length) {
      var found = groups.filter(function (group) { return group.items.length > 0; });
      if (!found.length) {
        return '<p class="chat__note">По этим моделям в магазинах пока пусто. ' +
          'Попробуйте уточнить запрос или посмотрите каталог.</p>';
      }

      var blocks = found.map(function (group) {
        var cheapest = group.items[0];
        // Остальные предложения скрыты до раскрытия.
        var visible = group.items.slice(0, 3);
        var rest = group.items.slice(3);
        var more = rest.length
          ? '<details class="chat__more">' +
            '<summary>Показать ещё ' + rest.length + ' ' + offersWord(rest.length) + '</summary>' +
            modelTable(rest) +
            '</details>'
          : '';
        return (
          '<section class="chat__model">' +
          '<h4 class="chat__model-title">' + esc(group.model) +
          (cheapest ? '<span class="chat__model-price">от ' + window.US.format.price(cheapest.price) + '</span>' : '') +
          '</h4>' +
          modelTable(visible) +
          more +
          '</section>'
        );
      }).join('');

      var missing = groups.filter(function (group) { return group.items.length === 0; })
        .map(function (group) { return group.model; });

      return (
        '<div class="chat__offers">' +
        '<h3 class="chat__subtitle">Предложения магазинов</h3>' +
        '<p class="chat__note">Парсеры искали те модели, которые советует ассистент.</p>' +
        blocks +
        (missing.length
          ? '<p class="chat__note">Не нашлось: ' + esc(missing.join(', ')) + '</p>'
          : '') +
        (result.elapsed ? '<p class="chat__note">Обход магазинов занял ' + result.elapsed + ' с.</p>' : '') +
        '</div>'
      );
    }

    var products = (result && result.items) || [];
    if (!products.length) {
      return '<p class="chat__note">В магазинах пока ничего не нашлось. Попробуйте другой запрос.</p>';
    }

    var rows = [];
    products.forEach(function (product) {
      (product.offers || []).forEach(function (offer) {
        rows.push({
          shop: offer.shop,
          price: offer.price,
          productUrl: offer.productUrl,
          reviewsCount: offer.reviewsCount,
          rating: offer.rating,
          sellerName: offer.sellerName,
          sellerRating: offer.sellerRating,
          stockCount: offer.stockCount,
          warranty: offer.warranty,
          returnPolicy: offer.returnPolicy,
        });
      });
    });
    rows.sort(function (a, b) { return (a.price || 0) - (b.price || 0); });

    return (
      '<div class="chat__offers">' +
      '<h3 class="chat__subtitle">Предложения магазинов</h3>' +
      '<p class="chat__note">Живые цены из парсеров, отсортированы по стоимости.</p>' +
      modelTable(rows.slice(0, 12)) +
      '</div>'
    );
  }

  function answerHtml(data, prices, offersState) {
    if (!data) return '';
    cleanAgentAnswer(data);
    if (data.error) {
      return '<p class="chat__error">' + esc(data.error) + '</p>' +
        '<p class="chat__note">Ниже — предложения магазинов, они не зависят от модели.</p>';
    }

    var parts = [];
    if (data.summary) parts.push('<p class="chat__summary">' + esc(data.summary) + '</p>');
    if (data.clarify) {
      parts.push(
        '<div class="chat__clarify" role="status">' +
        '<span class="chat__clarify-label">Нужно уточнение</span>' +
        '<p class="chat__clarify-text">' + esc(data.clarify) + '</p>' +
        '</div>'
      );
    }
    if (data.devices && data.devices.length) {
      var compareBlock = comparisonTable(data.devices, prices, offersState);
      if (data.verified) {
        compareBlock += '<p class="chat__note">Характеристики перепроверены моделью: явные ошибки исправлены.</p>';
      }
      var hasFull = data.devices.some(function (device) {
        return device.fullSpecs && device.fullSpecs.length;
      });
      if (hasFull) {
        parts.push(
          '<div class="chat-tabs" role="tablist">' +
          '<button type="button" role="tab" class="chat-tab chat-tab--active" data-chat-tab="compare" aria-selected="true">Сравнение</button>' +
          '<button type="button" role="tab" class="chat-tab" data-chat-tab="full" aria-selected="false">Все характеристики</button>' +
          '</div>' +
          '<div class="chat-tab-panel" data-chat-panel="compare">' + compareBlock + '</div>' +
          '<div class="chat-tab-panel" data-chat-panel="full" hidden>' + fullSpecsHtml(data.devices) + '</div>'
        );
      } else {
        parts.push(compareBlock);
      }
    }
    if (data.best) {
      parts.push(
        '<div class="chat__verdict">' +
        '<span class="chat__verdict-label">Что лучше</span>' +
        '<p class="chat__verdict-text">' + esc(data.best) + '</p>' +
        '</div>'
      );
    }
    return parts.join('');
  }

  function loadingHtml() {
    return (
      '<div class="chat__loading">' +
      '<span class="chat__dots"><i></i><i></i><i></i></span>' +
      '<span class="chat__loading-text">Модель подбирает варианты и сравнивает характеристики…</span>' +
      '</div>' +
      '<p class="chat__status">Как только модели будут готовы, парсеры пойдут искать их в магазинах.</p>'
    );
  }

  // Отрисовка диалога

  function messageHtml(message) {
    if (message.role === 'user') {
      return (
        '<div class="chat__message chat__message--user">' +
        '<p class="chat__bubble">' + esc(message.text) + '</p>' +
        '</div>'
      );
    }

    var inner;
    if (message.state === 'interrupted') {
      inner = '<p class="chat__note">Ответ не сохранился: страница была закрыта до конца запроса. ' +
        'Задайте вопрос заново.</p>';
    } else if (message.state === 'loading' || !message.answer) {
      inner = loadingHtml();
    } else {
      inner = answerHtml(message.answer, message.prices, message.offersState);
      if (message.offers) {
        inner += offersHtml(message.offers);
      } else if (!(message.answer.clarify && !(message.answer.devices || []).length)) {
        inner += '<p class="chat__status">Ищем эти модели в магазинах — это занимает до минуты…</p>';
      }
    }

    return '<div class="chat__message chat__message--bot">' + inner + '</div>';
  }

  function renderThread() {
    if (!threadEl) return;
    if (!current || !current.messages.length) {
      threadEl.innerHTML =
        '<p class="chat__hint">Задайте вопрос — например, «смартфон с хорошей камерой до 40 000». ' +
        'Подберём модели, сравним характеристики и найдём цены в магазинах.</p>';
      return;
    }
    threadEl.innerHTML = current.messages.map(messageHtml).join('');
    threadEl.scrollTop = threadEl.scrollHeight;
  }

  function saveCurrent() {
    if (!current) return;
    chats().update(current.id, {
      messages: current.messages,
      title: current.title,
      updatedAt: Date.now(),
    });
  }

  function historyFor(messages) {
    var result = [];
    messages.forEach(function (message) {
      if (message.role === 'user') {
        result.push({ role: 'user', content: message.text });
      } else if (message.answer) {
        var text = [message.answer.summary, message.answer.best].filter(Boolean).join(' ');
        if (text) result.push({ role: 'assistant', content: text.slice(0, 900) });
      }
    });
    return result.slice(-6);
  }


  function recentQueries(limit) {
    if (!window.US.chats) return [];
    var out = [];
    window.US.chats.list().forEach(function (chat) {
      if (chat.query && out.indexOf(chat.query) === -1) out.push(chat.query);
    });
    return out.slice(0, limit || 5);
  }

  // При открытии из истории отмечаем незавершённые ответы и догружаем предложения.
  function prepareLoaded() {
    if (!current || !current.messages) return;
    var changed = false;
    current.messages.forEach(function (message) {
      if (message.role !== 'assistant') return;
      if (message.answer && cleanAgentAnswer(message.answer)) changed = true;
      if (message.state === 'loading' && !message.answer) {
        message.state = 'interrupted';
        changed = true;
      }
    });
    if (changed) saveCurrent();
  }

  function resumeOffers() {
    if (!current || !current.messages) return;

    for (var i = current.messages.length - 1; i >= 0; i -= 1) {
      var message = current.messages[i];
      if (message.role !== 'assistant' || !message.answer || message.offers) continue;
      if (message.answer.error || !(message.answer.devices || []).length) return;

      message.state = 'answered';
      renderThread();

      var names = message.answer.devices.map(function (device) { return device.name; }).filter(Boolean).slice(0, 3);
      var prevQuery = '';
      for (var j = i - 1; j >= 0; j -= 1) {
        if (current.messages[j].role === 'user') { prevQuery = current.messages[j].text || ''; break; }
      }
      api().offers(names, { query: prevQuery, limit: 8 }).catch(function () { return { groups: [] }; }).then(function (result) {
        message.offers = result;
        message.state = 'done';
        renderThread();
        saveCurrent();
        refreshSidebar();
      });
      return;
    }
  }

  function ensureChat(query) {
    if (current) return current;
    current = chats().create(query);
    // Меняем адрес без перезагрузки, чтобы не потерять ответ.
    var hash = '#/chat?id=' + encodeURIComponent(current.id);
    window.history.replaceState(null, '', window.location.pathname + window.location.search + hash);
    refreshSidebar();
    return current;
  }

  function ask(query) {
    if (!threadEl) return;
    var chat = ensureChat(query);

    current.messages.push({ role: 'user', text: query });
    var bot = { role: 'assistant', state: 'loading', answer: null, offers: null };
    current.messages.push(bot);
    renderThread();
    saveCurrent();
    refreshSidebar();

    var history = historyFor(current.messages.slice(0, -2));
    var preferences = window.US.prefs ? window.US.prefs.payload() : null;
    var smartPromise = api().smartQuery(query)
      .catch(function () { return { query: query }; })
      .then(function (short) {
        return api().smart(query, history, {
          searchQuery: short.query || '',
          models: short.models || [],
          preferences: preferences,
          recentQueries: recentQueries(5),
        });
      })
      .catch(function (error) {
        return { error: error.message || 'Модель недоступна', devices: [] };
      });

    smartPromise.then(function (answer) {
      bot.answer = answer;
      bot.state = 'answered';
      bot.offersState = 'loading';
      if (!answer.error && window.US.notifications && chat) {
        window.US.notifications.add('Ответ помощника готов', chat.title, chat.id);
      }
      renderThread();
      saveCurrent();

      var names = (answer.devices || [])
        .map(function (device) { return device.name; })
        .filter(Boolean)
        .slice(0, 3);

      if (answer.clarify && !names.length) {
        // Для уточняющего вопроса предложения не запрашиваем.
        bot.offersState = 'done';
        bot.offers = null;
        bot.state = 'done';
        renderThread();
        saveCurrent();
        refreshSidebar();
        return;
      }

      var offersPromise = names.length
        ? api().offers(names, { query: query, limit: 8 }).catch(function () { return { groups: [] }; })
        : api().products(query).catch(function () { return { items: [] }; });

      offersPromise.then(function (result) {
        bot.offersState = 'done';
        var prices = {};
        (result.groups || []).forEach(function (group) {
          if (group.items && group.items.length) {
            var cheapest = group.items.reduce(function (min, item) {
              return (!min || item.price < min.price) ? item : min;
            }, null);
            if (cheapest) prices[group.model] = { price: cheapest.price, shop: cheapest.shop };
          }
        });
        bot.prices = prices;
        var total = (result.groups || []).reduce(function (sum, group) {
          return sum + group.items.length;
        }, 0);

        if (names.length && total === 0) {
          api().products(query)
            .catch(function () { return { items: [] }; })
            .then(function (fallback) {
              bot.offers = fallback;
              bot.state = 'done';
              renderThread();
              saveCurrent();
            });
          return;
        }

        bot.offers = result;
        bot.state = 'done';
        renderThread();
        saveCurrent();
        refreshSidebar();
      });
    });
  }

  // Страница чата

  function render(params) {
    var query = params.get('q') || '';
    var id = params.get('id') || '';

    current = id ? chats().get(id) : null;

    var main = window.US.layout.main();
    main.innerHTML =
      '<div class="page container chat-layout">' +
      sidebarHtml() +
      '<div class="chat">' +
      '<header class="chat__head">' +
      '<h1 class="chat__title">Умный поиск</h1>' +
      '<p class="chat__lead">Опишите, что ищете: «наушники для музыки до 15 000». ' +
      'Подберём модели, сравним характеристики и покажем, где выгоднее.</p>' +
      '</header>' +
      '<div class="chat__thread" data-thread></div>' +
      '<form class="chat__form" data-chat-form>' +
      '<input class="chat__input" type="text" name="q" autocomplete="off" ' +
      'placeholder="Что нужно купить?" aria-label="Запрос для умного поиска">' +
      '<button class="chat__submit" type="submit">Спросить</button>' +
      '</form>' +
      '</div>' +
      '</div>';

    threadEl = main.querySelector('[data-thread]');
    threadEl.addEventListener('click', onThreadClick);
    var form = main.querySelector('[data-chat-form]');
    var input = form.querySelector('.chat__input');

    prepareLoaded();
    renderThread();
    bindSidebar(main);

    if (query) ask(query);
    else resumeOffers();

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var value = (input.value || '').trim();
      if (value.length < 2) return;
      input.value = '';
      ask(value);
      input.focus();
    });

    document.title = 'Умный поиск — Умный Шопинг';
    window.scrollTo(0, 0);
    setTimeout(function () { input.focus(); }, 50);
  }

  window.US = window.US || {};
  window.US.views = window.US.views || {};
  window.US.views.chat = {
    render: render,
    // Запускаем запрос до открытия страницы.
    prefetch: function (query) {
      if (!query) return null;
      var chat = chats().create(query);
      window.US.router.navigate('/chat', new URLSearchParams({ id: chat.id }), { replace: true });
      return chat;
    },
    onParams: function () {},
    destroy: function () {
      threadEl = null;
      current = null;
    },
  };
})();
