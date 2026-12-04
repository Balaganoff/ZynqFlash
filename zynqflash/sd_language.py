"""English and Russian text for the offline installer."""
import re
from http.cookies import CookieError, SimpleCookie


ENGLISH = {
    "Прошивка NAND": "NAND installation",
    "Образ прошивки": "Firmware image",
    "При установке существующая система и пользовательские данные в NAND будут удалены.": "Installation erases the existing system and user data in NAND.",
    "Установить": "Install",
    "Ход выполнения": "Progress",
    "Ожидание операции": "Waiting for an operation",
    "Текущий этап": "Current stage",
    "Общий прогресс": "Overall progress",
    "Резервные копии": "Backups",
    "Свободно на SD": "Free SD space",
    "Копия NAND": "NAND backup",
    "Выберите копию": "Select a backup",
    "Создать копию": "Create backup",
    "Восстановить": "Restore",
    "Проверить копию": "Verify backup",
    "Скачать на ПК": "Download",
    "Удалить выбранную": "Delete selected",
    "Удалить все": "Delete all",
    "Информация о плате": "Board information",
    "Аппаратная конфигурация": "Hardware configuration",
    "Состояние": "Status",
    "Готов": "Ready",
    "N — отмена": "N — cancel",
    "Y — подтвердить": "Y — confirm",
    "ГиБ": "GiB",
    "МиБ": "MiB",
    " байт": " bytes",
    "Установить «": "Install «",
    "Система и пользовательские данные в NAND будут удалены.": "The system and user data in NAND will be erased.",
    "Восстановить выбранную копию? Система и данные в NAND будут заменены.": "Restore the selected backup? The system and data in NAND will be replaced.",
    "Удалить выбранную резервную копию?": "Delete the selected backup?",
    "Безвозвратно удалить все резервные копии с этой карты?": "Permanently delete all backups from this card?",
    "Установка": "Installing",
    "Проверка": "Checking",
    "Завершено": "Complete",
    "Ошибка": "Error",
    "Проверяем совместимость": "Checking compatibility",
    "Операция завершена": "Operation complete",
    "Операция остановлена": "Operation stopped",
    "Сначала выберите резервную копию": "Select a backup first",
    "Запускаем операцию": "Starting operation",
    "Модель не определена": "Unknown model",
    "Проверяем плату, разметку и загрузчик": "Checking the board, partition layout and bootloader",
    "Проверяем SHA-256 пакета": "Checking the package SHA-256",
    "Читаем NAND для резервной копии": "Reading NAND for backup",
    "Проверяем целостность резервной копии": "Verifying the backup",
    "Записываем резервную копию и сверяем NAND": "Restoring the backup and verifying NAND",
    "Проверяем образ и совместимость платы": "Checking the image and board compatibility",
    "Проверены NAND и коррекция ошибок": "NAND and ECC checked",
    "Исправлено битов ECC": "ECC-corrected bits",
    "Неисправимых ошибок": "Uncorrectable errors",
    "Резервная копия проверена": "Backup verified",
    "Записываем систему и переинициализируем раздел NAND": "Writing the system and reinitializing the NAND partition",
    "Читаем записанные данные для сверки": "Reading back the written data",
    "Системный раздел NAND записан": "NAND system partition written",
    "Системный том обновлён": "System volume updated",
    "Содержимое системного тома сверено": "System volume verified",
    "Загрузочный компонент записан и сверён": "Boot component written and verified",
    "Настраиваем установленную систему и закрываем тома NAND": "Configuring the installed system and closing NAND volumes",
    "Запись NAND проверена": "NAND installation verified",
    "Восстановленная NAND проверена": "Restored NAND verified",
    "Установка прервана": "Installation interrupted",
    "Предыдущее состояние восстановлено": "Previous state restored",
    "Автоматическое восстановление не удалось": "Automatic rollback failed",
    "Записываем и сверяем загрузочные компоненты": "Writing and verifying boot components",
    "Сценарий загрузки V1.2 на NAND отличается от проверенного": "The V1.2 NAND boot script differs from the verified script",
    "Команда платы превысила лимит": "Board command timed out after",
    "Команда платы завершилась с кодом": "Board command exited with code",
    "Чтение NAND завершилось с кодом": "NAND read exited with code",
    "Чтение NAND превысило лимит": "NAND read timed out after",
    "Неполное чтение": "Short read from",
    "Форматирование NAND": "Formatting NAND",
    " с\n": " s\n",
    "лимит ": "timeout ",
    "код ": "code ",
    "На SD отсутствуют пакеты для загрузки V1.2 из UBIFS": "The SD card lacks packages for V1.2 UBIFS boot",
    "Уже выполняется другая операция": "Another operation is already running",
    "Выберите образ прошивки": "Select a firmware image",
    "Выберите существующую резервную копию": "Select an existing backup",
    "Установка завершена успешно. Выключите питание, извлеките SD-карту, переключите перемычку на NAND и включите плату.": "Installation succeeded. Power off, remove the SD card, switch the jumper to NAND, then power on.",
    "Резервная копия создана и проверена": "Backup created and verified",
    "Целостность резервной копии подтверждена": "Backup integrity verified",
    "NAND восстановлена и проверена. Выключите питание перед извлечением SD-карты": "NAND restored and verified. Power off before removing the SD card.",
    "Резервная копия удалена": "Backup deleted",
    "Резервные копии удалены": "Backups deleted",
    "Микросхема NAND не подтверждена": "NAND chip could not be verified",
    "ID неизвестен": "unknown ID",
    "Подготовка": "Preparation",
    "Журнал на SD": "Log on SD",
    "Заключительная синхронизация": "Final sync",
    "Неизвестная операция": "Unknown operation",
    "Требуется подтверждение": "Confirmation required",
    "Форма устарела. Откройте страницу заново": "The form has expired. Reload the page.",
    "Linux, WebSDR, FPGA eRadioSDR v0911, драйвер АЦП, веб-приёмник и SSH.": "Linux, WebSDR, eRadioSDR v0911 FPGA, ADC driver, web receiver and SSH.",
    "Минимальная Linux-система, сеть, SSH и базовые системные службы.": "Minimal Linux with networking, SSH and basic system services.",
    "Linux, SSH, инструменты разработки, диагностики и отладки оборудования.": "Linux and SSH with development, diagnostics and hardware debugging tools.",
}
PHRASES = re.compile("|".join(map(re.escape, sorted(ENGLISH, key=len, reverse=True))))


def translate(text, language):
    return PHRASES.sub(lambda match: ENGLISH[match[0]], text) if language == "en" else text


def preferred_language(cookie, accept_language):
    try:
        cookies = SimpleCookie(cookie)
    except CookieError:
        cookies = SimpleCookie()
    if "zf_language" in cookies and cookies["zf_language"].value in {"en", "ru"}:
        return cookies["zf_language"].value
    weighted = []
    for entry in accept_language.split(","):
        locale, _, quality = entry.strip().lower().partition(";")
        locale = locale.split("-", 1)[0].strip()
        try:
            weight = float(quality.strip().removeprefix("q=")) if quality else 1
        except ValueError:
            continue
        if locale in {"en", "ru"} and 0 < weight <= 1:
            weighted.append((weight, locale))
    return max(weighted, key=lambda item: item[0])[1] if weighted else "en"
