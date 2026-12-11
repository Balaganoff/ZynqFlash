# Receiver C2 checkpoint — 2026-12-07

## Русский

Владелец решил пока пользоваться C2 на внутреннем тактировании 61,44 МГц. Новые измерения, перепайка и перезапуски платы в рамках сохранения результатов не требуются.

### Текущее состояние

- Экспериментальная плата Antminer S9 V1.3, FPGA eRadioSDR 0911.
- C2 записан в существующую систему NAND: внутренние 61,44 МГц, серверный поток 12 000 отсчётов/с, браузерный FIR.
- По предоставленному отчёту после перезапуска WebSDR новый клиент загрузил проверенный FIR из NAND и получил звук. Это постоянная установка, не временный запуск из RAM.
- Штатный C сохранён для отката; точные пути и команды находятся в локальном RECEIVER_C_HANDOFF.md.
- Холодное включение именно C2 после установки в NAND ещё не проверено. Ранее холодное включение штатного C подтверждено.
- Сохранены исправления DHCP и порядка запуска FCLK0 → FPGA → SDRDMA → WebSDR.

### Подтверждённые результаты по предоставленному отчёту

| Показатель | Штатный C | C2 |
|---|---:|---:|
| Спад браузерной АЧХ между приблизительно 557 и 3958 Гц, выход 48 кГц | 2,953 дБ | отклонение менее 0,02 дБ |
| То же, выход 44,1 кГц | 3,238 дБ | отклонение менее 0,02 дБ |
| Добавка к боковым окнам PCM около ±23,4375 Гц, выход 48 кГц | +1,29…+7,68 дБ | −0,16…+1,44 дБ |
| То же, выход 44,1 кГц | +2,72…+10,95 дБ | +0,03…+1,14 дБ |

Парное сравнение выполнено на одном серверном тракте; улучшение относится к браузерному FIR, а не к смене генератора. FIR использует 96 отсчётов и 256 фаз, сохраняет историю и дробную позицию между пакетами, поддерживает моно и оба канала I/Q.

За три минуты четыре одновременных клиента работали без пропусков последовательности, underrun, overrun, рестартов аудио и переподключений. Подтверждены оба канала I/Q и оба аппаратных водопада. Прирост потерь DMA и RX unstable равен нулю. Сквозная задержка RF → звук не измерялась.

### Сравнение и ограничения

- A2 — внешний генератор 54 МГц и исправленный браузерный FIR; C2 — внутренние 61,44 МГц и тот же подход к ресэмплингу для штатного потока 12 кГц.
- По измеренной ровности браузерной АЧХ A2 и C2 практически сравнялись.
- Более ранняя перегрузка C при одинаковом ручном усилении и повышенная ближняя юбка на отстройках 20–50 Гц остаются открытыми результатами RF-сравнения. FIR их не исправляет.
- Выигрыш SNR C около 10–11 дБ нельзя автоматически считать доказанным улучшением чувствительности. Уровень полезного тона также отличается, а шум с нагрузкой 50 Ом ниже лишь на 0,18–1,16 дБ в проверенных точках. Требуется разобраться с усилением и условиями источника.
- В паузе между A/A2 и C владелец обновил прошивку того же tinySA; железо, кабель и внешний аттенюатор 30 дБ остались прежними. Влияние обновления на RF-выход не установлено. Уровень и частотная опора не калибровались.
- Первое WebSocket-соединение после загрузки иногда закрывается; это наблюдалось у A и C до C2. Причина не установлена. Нельзя считать появление HTTP 200 доказательством готовности первого аудиосоединения.
- Это результаты конкретного стенда, не универсальная гарантия для других плат.

### Материалы и продолжение

Авторитетные подробности находятся в локальных reports/ABC_RECEIVER_COMPARISON_20261207.md и reports/RECEIVER_C_HANDOFF.md. Для C проверены 612 файлов измерений, для C2 — 262; контрольные списки остаются с локальными данными измерений. Сырые записи, дампы, персональные настройки и журналы в эту публичную заметку не включены.

Обновление статуса публикации от 11 декабря 2026 года: исходники A2/C2, тесты и очищенные отчёты уже опубликованы в ветке `stage16-audio-a2`, коммит `74d3794e2f1c5bdbe8321f23cda032d95a2d7c57`. Последующие коммиты уточняют handoff и MAC. Публикация исходников не означает пересборку установочного образа.

Рабочая удалённая ветка — `stage16-audio-a2`; опубликованная установочная версия и основная документация — в `main`. Прежние завершённые ветки убраны при уборке репозитория, их коммиты сохранены в истории Git. Старое имя `stage16-universal-platform/audio-a2` относится к локальной истории.

Текущая рекомендация — оставить C2 для эксплуатации. При следующем отдельном этапе проверить холодное включение C2, исследовать первый WebSocket и при необходимости уточнить спорные RF-различия. Сейчас оборудование не изменять.

## English

The owner chose to keep using C2 with the internal 61.44 MHz clock. According to the supplied bench report, C2 is installed persistently in NAND, serves 12 ksample/s audio and loads the verified browser FIR after a WebSDR restart. Stock C is preserved for rollback.

Paired C/C2 measurements show that the browser response drop of 2.953/3.238 dB at 48/44.1 kHz output was reduced to below 0.02 dB. Additional packet-rate side components and resampling images were reduced. Four clients ran for three minutes without new sequence gaps, audio underruns/overruns, reconnects or DMA losses. These are bench observations, not general hardware guarantees.

The improvement belongs to the browser resampler. RF close-in skirts, overload behaviour and the unexplained historical SNR difference remain separate issues. The same tinySA hardware was used, but its firmware changed between the historical series. No calibrated source or independent frequency reference was used.

A full cold boot of C2 has not yet been checked. The pre-existing first-WebSocket failure remains unresolved. Publication status updated 2026-12-11: A2/C2 source, tests and sanitized reports were published in `stage16-audio-a2` at `74d3794e2f1c5bdbe8321f23cda032d95a2d7c57`. This does not constitute a rebuilt installer image.

eRadioSDR, Linux, U-Boot, Buildroot and other upstream components retain their original authorship and applicable licences.
