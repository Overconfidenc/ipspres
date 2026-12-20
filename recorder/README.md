# Record and Replay

A Chrome extension that records a session in the active tab and exports a Playwright script plus a JSON trace. The trace stores the page URL, a compact snapshot of the element (tag, stable selector, a few attributes, a short text snippet), and the action. The script replays that flow.

Passwords are not written into the script or the trace. A password field becomes `process.env.RECORDER_PASSWORD`.

## English

### Load the extension

1. Open `chrome://extensions`.
2. Turn on **Developer mode**.
3. Click **Load unpacked**.
4. Choose the `recorder/extension` folder.

On this machine that folder is `D:\tipsy-balance\recorder\extension`.

Pin the extension if you want the icon on the toolbar. The same unpacked folder also loads in Edge (`edge://extensions`).

### Record

1. Open the site you want to capture (an `http` or `https` page).
2. Click the extension icon and choose **Start recording**. The badge shows `REC`.
3. Use the page: clicks, typing, selects, Enter / Tab / Escape and shortcuts, form submits, link clicks, and in-page URL changes.
4. Click **Stop**, or click **Export script** (export stops the recording).

Recording follows the tab that was active when you pressed start. It does not follow other tabs or iframes.

### Export

**Export script** downloads two files into your Downloads folder:

- `recording-YYYYMMDD-HHMMSS.spec.ts` — Playwright test
- `recording-YYYYMMDD-HHMMSS.json` — the trace

Selectors prefer `data-testid`, then a stable `id`, then `name`, then role and accessible name, then a short CSS path.

### Run the replay

From `D:\tipsy-balance\recorder`:

```powershell
npm install
npx playwright install chromium
```

Copy both exported files into that folder. If the recording filled a password field:

```powershell
$env:RECORDER_PASSWORD = "your-password"
npx playwright test .\recording-YYYYMMDD-HHMMSS.spec.ts
```

```bash
export RECORDER_PASSWORD='your-password'
npx playwright test recording-YYYYMMDD-HHMMSS.spec.ts
```

`npm test` runs the selector and script-generation tests without a browser.

### Limits

- One tab, top frame only.
- A site that changes its markup can break a replay.
- File inputs are noted in the script; the chosen file is not replayed.
- `chrome://` pages cannot be recorded.

## Русский

Расширение для Chrome записывает сессию в активной вкладке и сохраняет скрипт Playwright и JSON-трассу. В трассе — адрес страницы, короткий снимок элемента (тег, устойчивый селектор, несколько атрибутов, фрагмент текста) и само действие.

Пароли в скрипт и в трассу не попадают. Поле пароля превращается в `process.env.RECORDER_PASSWORD`.

### Установка расширения

1. Откройте `chrome://extensions`.
2. Включите **Режим разработчика**.
3. Нажмите **Загрузить распакованное расширение**.
4. Укажите папку `recorder/extension`.

На этой машине это `D:\tipsy-balance\recorder\extension`.

Иконку можно закрепить на панели. Та же папка загружается и в Edge (`edge://extensions`).

### Запись

1. Откройте сайт (`http` или `https`).
2. Нажмите иконку расширения и **Start recording**. На значке появится `REC`.
3. Работайте со страницей: клики, ввод текста, выбор в списках, Enter / Tab / Escape и сочетания клавиш, отправка форм, переходы по ссылкам и смена адреса внутри страницы.
4. Нажмите **Stop** или сразу **Export script** — экспорт останавливает запись.

Пишется только вкладка, которая была активна в момент старта. Другие вкладки и iframe не записываются.

### Экспорт

**Export script** кладёт в «Загрузки» два файла:

- `recording-YYYYMMDD-HHMMSS.spec.ts` — тест Playwright
- `recording-YYYYMMDD-HHMMSS.json` — трасса

Селекторы выбираются так: `data-testid`, затем устойчивый `id`, затем `name`, затем роль и доступное имя, затем короткий CSS-путь.

### Повтор

В `D:\tipsy-balance\recorder`:

```powershell
npm install
npx playwright install chromium
```

Скопируйте оба файла экспорта в эту папку. Если в записи заполнялся пароль:

```powershell
$env:RECORDER_PASSWORD = "ваш-пароль"
npx playwright test .\recording-YYYYMMDD-HHMMSS.spec.ts
```

```bash
export RECORDER_PASSWORD='ваш-пароль'
npx playwright test recording-YYYYMMDD-HHMMSS.spec.ts
```

`npm test` проверяет сборку селекторов и генерацию скрипта без браузера.

### Ограничения

- Одна вкладка, только основной фрейм.
- Если вёрстка сайта изменится, повтор может сломаться.
- Выбор файла отмечается в скрипте, но сам файл не подставляется.
- Страницы `chrome://` записать нельзя.
