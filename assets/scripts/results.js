import '../styles/results.css';
import '../styles/review.css';
import './review';

$(function () {
    if (document.getElementById('check-processing')?.dataset.processing !== 'true') return;
    const checkId = window.location.pathname.split('/').pop();
    const timer = setInterval(async () => {
        try {
            const response = await fetch('/api/results/ready/' + checkId);
            if (response.ok && (await response.json()).is_ended) {
                clearInterval(timer);
                window.location.reload();
            }
        } catch (_) { }
    }, 10000);
});
$(function () {
    const $enable = $("#enable-debug-logs");
    const $diag = $("#check-diagnostics");
    if ($diag.length === 0 || $enable.length === 0) return;

    const check_id = window.location.pathname.split('/').pop();
    const $stage = $("#diag-stage");
    const $lastErr = $("#diag-last-error");
    const $toggle = $("#toggle-logs");
    const $panel = $("#logs-panel");
    const $logsText = $("#logs-text");
    const $more = $("#logs-more");

    let logsOffset = 0;
    const logsPageSize = 100;

    const LOGS_URL = "/api/results/logs/" + check_id;

    function fetchLogs(limit, offset, levels) {
        const query = {
            limit: limit,
            offset: offset,
            levels: (levels || []).join(","),
        };
        return $.get(LOGS_URL + "?" + $.param(query));
    }

    function showLoadError(prefix, err) {
        const status = err && err.status ? err.status : "n/a";
        const msg = `${prefix}: не удалось загрузить логи (status=${status})`;
        console.error(msg, err || "");
        $stage.text("—");
        $lastErr.text(msg);
        $diag.show();
    }

    function refreshDiagnostics() {
        fetchLogs(3, 0, ["ERROR", "WARNING"]).then(res => { // errors and warnings only
            const rows = (res && res.rows) || [];
            if (!rows.length) {
                $stage.text("—");
                $lastErr.text("WARNING/ERROR не найдено.");
                $diag.show();
                return;
            }

            const last = rows[0];
            $stage.text(last.stage || "—");
            $lastErr.text(last.message || "—");
            $diag.show();
        }).catch(() => {
            showLoadError("Диагностика", arguments[0]);
        });
    }

    function appendLogsPage() {
        fetchLogs(logsPageSize, logsOffset).then(res => {
            const rows = (res && res.rows) || [];
            const lines = rows.map(r =>
                `[${r.timestamp}] ${r.stage || "-"} ${r["service-name"] || "-"} ${r.levelname || "-"}: ${r.message}`
            );

            if (lines.length) {
                const prev = $logsText.text();
                $logsText.text(prev ? (prev + "\n" + lines.join("\n")) : lines.join("\n"));
                logsOffset += rows.length;
            }
        }).catch(() => {
            const err = arguments[0];
            const status = err && err.status ? err.status : "n/a";
            const msg = `Логи: не удалось загрузить (status=${status})`;
            console.error(msg, err || "");
            const prev = $logsText.text();
            $logsText.text(prev ? (prev + "\n" + msg) : msg);
        });
    }

    $toggle.on("click", () => {
        const nowVisible = !$panel.is(":visible");
        $panel.toggle();
        $toggle.text(nowVisible ? "Скрыть логи" : "Показать логи");
        if (nowVisible && !$logsText.text()) {
            appendLogsPage();
        }
    });

    $more.on("click", appendLogsPage);

    let diagIntervalId = null;
    let debugEnabled = false;

    function enableDebugLogs() {
        debugEnabled = true;
        $enable.text("Скрыть тех. логи");
        refreshDiagnostics();
        if (diagIntervalId === null) {
            diagIntervalId = setInterval(refreshDiagnostics, 10000);
        }
    }

    function disableDebugLogs() {
        debugEnabled = false;
        $enable.text("Тех. логи");
        if (diagIntervalId !== null) {
            clearInterval(diagIntervalId);
            diagIntervalId = null;
        }
        $panel.hide();
        $toggle.text("Показать логи");
        $diag.hide();
    }

    $enable.on("click", () => {
        if (debugEnabled) {
            disableDebugLogs();
        } else {
            enableDebugLogs();
        }
    });
});

document.querySelectorAll('.toggleresult').forEach(item => {
    item.addEventListener('click', event => {
        const nextRow = item.parentNode.nextElementSibling;
        if (nextRow.classList.contains('hidden')) {
            nextRow.classList.remove('hidden');
            nextRow.classList.add('visible');
        } else {
            nextRow.classList.add('hidden');
            nextRow.classList.remove('visible');
        }
    });
});

const toggleButtonResult = document.getElementById('toggleButtonResult');
if (toggleButtonResult) {
    toggleButtonResult.addEventListener('click', () => {
        const button = document.getElementById('toggleButtonResult');
        if (button.innerHTML.trim() === '<i class="bi bi-chevron-double-down"></i>') {
            button.innerHTML = '<i class="bi bi-chevron-double-up"></i>';
            document.querySelectorAll('.hidden').forEach(row => {
                row.classList.remove('hidden');
                row.classList.add('visible');
            });
        } else {
            button.innerHTML = '<i class="bi bi-chevron-double-down"></i>';
            document.querySelectorAll('.visible').forEach(row => {
                row.classList.remove('visible');
                row.classList.add('hidden');
            });
        }
    });
}
