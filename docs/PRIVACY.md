# Политика конфиденциальности AirMouse

_Черновик. Перед публичным релизом его должен проверить юрист: сбор данных о пользователях из ЕС попадает под GDPR, из России — под 152-ФЗ._

## Коротко

AirMouse обрабатывает изображение с камеры **только на вашем компьютере**, чтобы двигать курсор. Видео с камеры **никогда не покидает устройство**, не сохраняется на диск и не передаётся в сеть.

AirMouse может отправлять анонимную статистику работы и отчёты об ошибках, но **только если вы это разрешили**. По умолчанию отправка выключена. Пока вы не нажали «Разрешить», AirMouse не делает ни одного сетевого запроса.

## Что обрабатывается на устройстве и никуда не уходит

- Кадры с камеры и точки руки/лица от MediaPipe.
- То, что вы печатаете и нажимаете (AirMouse эмулирует мышь и клавиши, но не записывает ввод).
- Содержимое буфера обмена (используется только для страниц блокнота).
- Ваши файлы, имя пользователя, пути к файлам.

## Что отправляется, если вы разрешили телеметрию

Отправляется на сервер проекта (`ams.veranix.xyz`):

- случайный номер установки (не связан с вашим именем, почтой или аккаунтом);
- версия AirMouse, название и версия ОС, версия Python, число ядер процессора;
- язык интерфейса и грубая локаль системы (например, `ru`, `en`);
- события: запуск и завершение сеанса с выбранным режимом и длительностью;
- при сбое: тип исключения и трассировка, из которой удалены абсолютные пути, имя пользователя и домашняя папка.

Грубый регион (страна) может определяться на сервере по IP-адресу соединения. Точное местоположение не собирается.

## Чего телеметрия не отправляет никогда

Изображение с камеры, снимки экрана, нажатия клавиш, набранный текст, буфер обмена, содержимое файлов, абсолютные пути, имя пользователя, почту.

## Ваш контроль

- Согласие спрашивается один раз при первом запуске. Можно отказаться.
- Изменить выбор можно позже в настройках (пункт «Диагностика»).
- Полностью отключить сборку можно переменной окружения `AIRMOUSE_TELEMETRY_URL=""`.
- Удалить накопленные локальные логи: папка `logs` в каталоге настроек.

## Где хранятся данные на устройстве

- Windows: `%APPDATA%\AirMouse\`
- Linux: `~/.config/AirMouse/`

Там лежат: `settings.json` (настройки), `install_id` (случайный номер), `logs/` (ротируемые локальные логи без кадров и нажатий).

---

# AirMouse Privacy Policy

_Draft. Have a lawyer review it before a public release: collecting data from EU users falls under the GDPR._

## In short

AirMouse processes the camera image **only on your computer** to move the cursor. The camera video **never leaves the device**, is not written to disk and is not sent over the network.

AirMouse can send anonymous usage statistics and crash reports, but **only if you allow it**. It is off by default. Until you press "Allow", AirMouse makes no network request at all.

## Processed on the device and never sent

- Camera frames and the hand/face landmarks from MediaPipe.
- What you type and press (AirMouse emulates the mouse and keys but does not record input).
- Clipboard contents (used only for notebook pages).
- Your files, user name and file paths.

## Sent only if you allow telemetry

Sent to the project server (`ams.veranix.xyz`):

- a random install id (not tied to your name, email or account);
- the AirMouse version, OS name and version, Python version, CPU count;
- the interface language and the coarse system locale (e.g. `ru`, `en`);
- events: a session start and end with the chosen mode and duration;
- on a crash: the exception type and a traceback with absolute paths, user name and home directory removed.

A coarse region (country) may be derived server-side from the connection's IP address. Precise location is not collected.

## Never sent, by design

The camera image, screenshots, keystrokes, typed text, the clipboard, file contents, absolute paths, user name, email.

## Your control

- Consent is asked once on first run; you can decline.
- You can change the choice later in settings ("Diagnostics").
- You can disable collection entirely with the environment variable `AIRMOUSE_TELEMETRY_URL=""`.
- Delete local logs: the `logs` folder in the settings directory.
