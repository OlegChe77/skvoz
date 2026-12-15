# Сторонние компоненты

Код Skvoz (файлы этого репозитория) распространяется по лицензии MIT, см. [LICENSE](LICENSE).
Архив `skvoz.zip` дополнительно содержит программы других авторов. Skvoz запускает их как отдельные процессы и не изменяет; у каждой своя лицензия.

| Компонент | Папка в архиве | Лицензия | Исходный код |
|---|---|---|---|
| zapret (winws, ip2net, mdig, файлы `fake/*.bin`) | `zapret\` | условия автора, см. репозиторий | https://github.com/bol-van/zapret |
| WinDivert (`WinDivert.dll`, `WinDivert64.sys`) | `zapret\` | LGPL-3.0 или GPL-2.0 на выбор | https://github.com/basil00/WinDivert |
| Cygwin (`cygwin1.dll`, нужна winws) | `zapret\` | LGPL-3.0 | https://cygwin.com/git/ |
| Xray-core (`xray.exe`, `geoip.dat`, `geosite.dat`) | `xray\` | MPL-2.0, текст в `xray\LICENSE` | https://github.com/XTLS/Xray-core |
| Python 3.11 (embeddable) | `python\` | PSF License, текст в `python\LICENSE.txt` | https://www.python.org/ |

Двоичные файлы zapret и Xray взяты без изменений из официальных релизов на GitHub (программа сверяет их SHA-256 при установке). Исходный код каждой версии доступен по ссылкам выше.

Код QR-кодов (`qr.py`) перенесён с библиотеки [QR Code generator](https://github.com/nayuki/QR-Code-generator) Nayuki (MIT License, Copyright (c) Project Nayuki).

Списки серверов VPN не входят в программу: она скачивает их при работе из открытых источников ([igareck/vpn-configs-for-russia](https://github.com/igareck/vpn-configs-for-russia), kort0881, VPN Gate и подписки пользователя).