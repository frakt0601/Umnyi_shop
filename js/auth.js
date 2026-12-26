(function () {
  'use strict';

  const firebaseConfig = {
    apiKey: 'AIzaSyAmQzzHgNjhOFiTTjcbL4dFCaJvx922w_U',
    authDomain: 'umnyi-shop.firebaseapp.com',
    projectId: 'umnyi-shop',
    storageBucket: 'umnyi-shop.firebasestorage.app',
    messagingSenderId: '846955754855',
    appId: '1:846955754855:web:b1b97620622f87bfe82bc2',
  };

  let sdk, auth, user;

  async function init() {
    const load = async () => {
      const [app, methods] = await Promise.all([
        import('https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js'),
        import('https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js'),
      ]);
      const service = methods.initializeAuth(app.initializeApp(firebaseConfig), {
        persistence: methods.browserSessionPersistence,
      });
      await service.authStateReady();
      return [methods, service];
    };
    let timer;
    try {
      [sdk, auth] = await Promise.race([
        load(), new Promise((resolve, reject) => { timer = setTimeout(reject, 8000); }),
      ]);
    } finally { clearTimeout(timer); }
    user = auth.currentUser;
    window.US.data.CURRENT_USER = user ? {
      name: user.displayName || user.email.split('@')[0],
      email: user.email,
      region: 'Не указан',
      memberSince: new Date(user.metadata.creationTime).toLocaleDateString('ru-RU'),
      priorities: [], favoriteCategories: [],
    } : null;
  }

  function key(name) {
    return 'umnyi-shop:' + name + (user ? ':' + user.uid : '');
  }

  var AUTH_ERRORS = {
    'auth/email-already-in-use': 'Эта почта уже зарегистрирована. Перейдите на вкладку «Вход».',
    'auth/weak-password': 'Пароль слишком простой: выберите минимум 6 символов.',
    'auth/invalid-email': 'Проверьте адрес электронной почты.',
    'auth/invalid-credential': 'Неверная почта или пароль.',
    'auth/user-not-found': 'Аккаунт не найден. Проверьте почту или зарегистрируйтесь.',
    'auth/wrong-password': 'Неверный пароль.',
    'auth/network-request-failed': 'Нет связи с Firebase. Проверьте подключение.',
    'auth/too-many-requests': 'Слишком много попыток. Попробуйте позже.',
    'auth/operation-not-allowed': 'Вход по почте и паролю отключён в настройках Firebase.',
  };

  function authError(reason) {
    return (reason && AUTH_ERRORS[reason.code]) || 'Не удалось выполнить вход. Проверьте почту и пароль.';
  }

  function loginPage() {
    const main = window.US.layout.main();
    document.title = 'Вход — Умный Шопинг';

    if (!auth) {
      main.innerHTML =
        '<section class="panel sign-in"><h1>Личный кабинет</h1>' +
        '<p>Для входа нужен доступ к Firebase. Проверьте подключение к интернету.</p>' +
        '<button type="button" class="button">Повторить</button></section>';
      main.querySelector('button').onclick = () => location.reload();
      return;
    }

    main.innerHTML =
      '<section class="panel sign-in">' +
      '<h1>Личный кабинет</h1>' +
      '<div class="auth-tabs" role="tablist" aria-label="Вход или регистрация">' +
      '<button type="button" class="auth-tab auth-tab--active" role="tab" aria-selected="true" data-auth-tab="login">Вход</button>' +
      '<button type="button" class="auth-tab" role="tab" aria-selected="false" data-auth-tab="register">Регистрация</button>' +
      '</div>' +
      '<form method="post" data-auth-form="login">' +
      '<label>Электронная почта<input type="email" name="email" required autocomplete="username" maxlength="254"></label>' +
      '<label>Пароль<input type="password" name="password" minlength="6" required autocomplete="current-password" placeholder="Минимум 6 символов"></label>' +
      '<div role="alert" hidden></div>' +
      '<button class="button button--primary" type="submit">Войти</button>' +
      '</form>' +
      '<form method="post" data-auth-form="register" hidden>' +
      '<label>Логин<input type="text" name="login" required minlength="2" maxlength="30" autocomplete="nickname" placeholder="Как вас показывать, например alex"></label>' +
      '<label>Электронная почта<input type="email" name="email" required autocomplete="email" maxlength="254"></label>' +
      '<label>Пароль<input type="password" name="password" minlength="6" required autocomplete="new-password" placeholder="Минимум 6 символов"></label>' +
      '<label>Повторите пароль<input type="password" name="repeat" minlength="6" required autocomplete="new-password"></label>' +
      '<div role="alert" hidden></div>' +
      '<button class="button button--primary" type="submit">Зарегистрироваться</button>' +
      '</form></section>';

    const loginForm = main.querySelector('form[data-auth-form="login"]');
    const registerForm = main.querySelector('form[data-auth-form="register"]');

    function showTab(name) {
      const register = name === 'register';
      loginForm.hidden = register;
      registerForm.hidden = !register;
      main.querySelectorAll('[data-auth-tab]').forEach(function (tab) {
        const active = tab.getAttribute('data-auth-tab') === name;
        tab.classList.toggle('auth-tab--active', active);
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      main.querySelectorAll('[role=alert]').forEach(function (element) { element.hidden = true; });
    }

    main.querySelectorAll('[data-auth-tab]').forEach(function (tab) {
      tab.addEventListener('click', function () { showTab(tab.getAttribute('data-auth-tab')); });
    });

    loginForm.onsubmit = async function (event) {
      event.preventDefault();
      const error = loginForm.querySelector('[role=alert]');
      error.hidden = true;
      const buttons = loginForm.querySelectorAll('button');
      buttons.forEach(function (button) { button.disabled = true; });
      try {
        await sdk.signInWithEmailAndPassword(auth, loginForm.email.value.trim(), loginForm.password.value);
        location.reload();
      } catch (reason) {
        error.textContent = authError(reason);
        error.hidden = false;
        buttons.forEach(function (button) { button.disabled = false; });
      }
    };

    registerForm.onsubmit = async function (event) {
      event.preventDefault();
      const error = registerForm.querySelector('[role=alert]');
      error.hidden = true;
      if (registerForm.password.value !== registerForm.repeat.value) {
        error.textContent = 'Пароли не совпадают. Введите одинаковый пароль два раза.';
        error.hidden = false;
        return;
      }
      const login = registerForm.login.value.trim();
      const button = registerForm.querySelector('button[type=submit]');
      button.disabled = true;
      try {
        const credential = await sdk.createUserWithEmailAndPassword(
          auth, registerForm.email.value.trim(), registerForm.password.value);
        await sdk.updateProfile(credential.user, { displayName: login });
        location.reload();
      } catch (reason) {
        error.textContent = authError(reason);
        error.hidden = false;
        button.disabled = false;
      }
    };
  }

  async function logout() {
    await sdk.signOut(auth);
    location.reload();
  }

  window.US.auth = { init, key, loginPage, logout };
})();
