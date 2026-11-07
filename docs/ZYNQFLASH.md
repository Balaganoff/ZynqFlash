# ZynqFlash

ZynqFlash — host-side Python CLI для перечисления интерфейсов, read-only Linux inventory через SSH, копирования уже полученных backup artifacts с привязкой к экземпляру платы, упаковки firmware artifacts с JSON manifest/SHA256 и подготовки точного dry-run плана. Python 3.10+, runtime dependencies отсутствуют. Установка в пользовательское окружение:

```sh
python3 -m venv "$HOME/.local/venvs/zynqflash"
"$HOME/.local/venvs/zynqflash/bin/pip" install .
mkdir -p "$HOME/.local/bin"
ln -sfn "$HOME/.local/venvs/zynqflash/bin/zynqflash" "$HOME/.local/bin/zynqflash"
export PATH="$HOME/.local/bin:$PATH"
zynqflash --help
```

В development checkout эквивалентно `python3 -m zynqflash ...`.

## Команды

- `detect`: перечисляет локальные tty и профиль-кандидат. Сетевой поиск не делает. `--host user@host` выполняет только явно указанный SSH запрос со `StrictHostKeyChecking=yes` и `UpdateHostKeys=no`, оценивает совпадение SoC/board-family токенов и явно отмечает, что PCB revision не установлена программно.
- `inspect --host root@...`: выполняет ограниченный набор чтения `/proc`, device-tree, MTD, network и mounts; сохраняет JSON. Ни root shell, ни произвольные пользовательские команды не передаются.
- `backup --source-dir DIR --board-id ID --output DIR`: копирует существующий каталог локальных artifacts, сначала проверяет исходный `SHA256SUMS`, формирует новый instance-bound manifest и checksums. Это **не** читает плату, NAND, U-Boot environment или UART.
- `build`: показывает Buildroot make command. `--execute` выполняет только локальную сборку.
- `package`: создает firmware directory, `board-profile.json`, `manifest.json`, `SHA256SUMS`, README и копии явно переданных `NAME=PATH` файлов.
- `verify DIR`: проверяет формат, profile, размеры и все SHA256; backup verifier при желании принимает ожидаемый `--board-id`.
- `flash`: валидирует profile, package, размер/target и для UBI проверяет eraseblock alignment размера, UBI EC header magic/CRC, VID/data offsets и совпадение заявленного профиля с NAND page/PEB geometry, затем печатает plan. `--apply` намеренно завершится ошибкой: в текущем выпуске нет write engine.
- `recover`: выводит профильную ручную схему; UART/U-Boot выполнение отключено.
- `report`: создает Markdown report из профиля и опционального JSON inventory.
- `menu`: небольшой интерактивный терминальный список.

Примеры в [`../examples/`](../examples/).

## Профили

`profiles/antminer-s9-xc7010-v1.2.json` хранит аппаратные сведения, NAND layout, ECC оговорки, U-Boot offsets, интерфейсы, ограничения и recovery статус. `v1.2` в ID следует физической маркировке/сообщению, тогда как локальная схема обозначена Rev V1.0. Профиль валидирует границы/выравнивание и пересечения MTD partitions, но это не автоматическая аппаратная идентификация: `detect` не может отличить похожую плату только по наличию tty.

Добавление профиля: скопировать JSON, присвоить уникальный board ID, сохранить источник каждого числа и отделить measured от assumed. Не переносить environment/ECC/BBT offsets между U-Boot build или ревизиями.

## Package format

Фактический package включает `manifest.json`, `board-profile.json`, выбранные artifacts, `SHA256SUMS`, README. Проект поддерживает имена `BOOT.BIN`, `image.ub`, `boot.scr`, `rootfs.ubi` как обычные component filenames; конкретный комплект не обязан содержать их все. Package manifest фиксирует board profile, SHA256 каждого файла и `write_performed:false`.

## Safety и текущий статус

Write execution выключен. Никаких настоящих NAND/SD операций ZynqFlash не проводит, даже с `flash --apply`. Не считайте dry-run план разрешением на физическую запись. Для будущего write engine требуются самостоятельные адаптеры для каждого ECC/controller path, stable device identity, проверка backup provenance, bad-block map, readback и recovery; проектные captures не являются ECC-validated универсальным recovery image. Верификация package/backup проверяет согласованность хешей, а не безопасность ECC или правильность образа для платы.

`zynqflash/simulators.py` содержит фикстуру FakeUart и parser для ограниченного U-Boot banner/prompt transcript; это только unit-test fixture, не UART hardware driver или полноценная U-Boot emulator. Автоматическая NAND acquisition и запись не реализованы. `tests/test_zynqflash.py` использует синтетические временные каталоги и transcript; настоящая прошивка не тестировалась и запрещена в рамках этой разработки. В проверочной среде wheel собран через `setuptools.build_meta` и изолированно запущен через `python -m zynqflash`; `python3 -m pip` там отсутствует, поэтому пользовательская установка через pip документирована, но именно pip install не выполнен.
