# Проверка лицензий DNO.Disk Info 2.1.4

Собственная часть: Freeware + restricted Source Available (No Derivatives). Собственный репозиторий закрытый; Linux-пакет содержит читаемые файлы Python в составе разрешённого дистрибутива.

- PyQt6 (GPLv3) полностью удалён из активного кода, сборочных рецептов и нового дистрибутива. GUI: PySide6 Essentials и Shiboken6 6.6.3.1 (LGPLv3) с Qt 6.6.3. Выбрана версия, поддерживающая Python 3.8 в ROSA. Qt 6.6.3 — историческая версия; при переходе системы на новый Python следует обновить Qt/PySide до поддерживаемого выпуска.
- Windows: используется PyInstaller onedir, DLL и модули PySide6 отдельные. Qt Core/Gui/Widgets/Network/SVG, плагины платформы и изображений; QtImageFormats, Mesa 11.2.2 + LLVM 3.6.2 (software OpenGL). Python 3.11.0, runtime Microsoft, SQLite, OpenSSL/libffi и прочие уведомления учтены в материалах Python. 
- Linux: пакет x86_64 с выбранными библиотеками PySide6/Qt и ICU 56.1; системный Python 3.8–3.12 и системные зависимости Qt/XCB/Wayland, smartmontools, util-linux и pkexec. Не требует PyQt6. Сторонние динамические библиотеки заменяемы пользователем.
- Smartctl 7.5 r5714 (git 22539e09, AppVeyor, GPL-2.0-or-later) используется отдельным процессом через CLI и JSON. Исходный архив релиза 7.5 содержит ревизию 5714, текст GPL и оригинальные уведомления. Windows поставляет отдельный smartctl.exe и drivedb.h; ROSA использует системный smartmontools.
- В публичном архиве сторонних исходников находятся исходники Qt по точному upstream-тегу v6.6.3, PySide/Shiboken 6.6.3.1 (версия подтверждена в .cmake.conf), ICU, Mesa, LLVM, smartmontools. Собственный исходный код DNO.Disk Info не входит в этот архив. Точные сборочные патчи предустановленных third-party бинарников следует сверять с происхождением поставщика; наличие базовых версий исходников не означает проверенную битовую воспроизводимость.
- На странице распространения разместить обновлённые сборки, лицензионный комплект и соответствующие исходники рядом с ними. Не выкладывать старую 2.1.3 под несовместимой с GPL лицензией; проверить обязательства по прежним распространениям отдельно. Сторонние лицензии имеют приоритет для своих компонентов.

Источники: https://riverbankcomputing.com/commercial/license-faq ; https://doc.qt.io/qtforpython-6/ ; https://www.qt.io/development/open-source-lgpl-obligations ; https://www.smartmontools.org/ .
