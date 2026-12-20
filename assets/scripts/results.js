import { DataTable, badge } from './data_table';
import '../styles/results.css';

$(function(){
        if($("#stats_table").length > 0){
            let pdfDoc,
                pageNum,
                pageIsRendering,
                pageNumIsPending,
                scale,
                canvas,
                ctx,
                currentPage;
            
            const renderPage = num => {
                pageIsRendering = true;
            
                pdfDoc.getPage(num).then(page => {
                    const viewport = page.getViewport({ scale });
                    canvas.height = viewport.height;
                    canvas.width = viewport.width;
            
                    const renderCtx = {
                        canvasContext: ctx,
                        viewport
                    };
            
                    page.render(renderCtx).promise.then(() => {
                        pageIsRendering = false;
            
                        if (pageNumIsPending !== null) {
                            renderPage(pageNumIsPending);
                            pageNumIsPending = null;
                        }
                    });
            
                    $('#page-num')[0].textContent = num;
                });
            };
            
            const queueRenderPage = num => {
                if (pageIsRendering) {
                    pageNumIsPending = num;
                } else {
                    renderPage(num);
                }
            };
            
            const showPrevPage = () => {
                if (pageNum <= 1) {
                    return;
                }
                pageNum--;
                queueRenderPage(pageNum);
            };
            
            const showNextPage = () => {
                if (!pdfDoc || pageNum >= pdfDoc.numPages) {
                    return;
                }
                pageNum++;
                queueRenderPage(pageNum);
            };
            
            const toggleAllVerdicts = () => {
                $('.accordian-body').collapse('toggle');
            };
            
            if ($("#pdf_download").length !== 0) {
                var href = $("#pdf_download").attr('href');
                pdfDoc = null;
                pageNum = 1;
                pageIsRendering = false,
                    pageNumIsPending = null;
                scale = 1.1;
                canvas = $("#the-canvas")[0];
                ctx = canvas.getContext("2d");
                var href = $("#pdf_download").attr('href');
                pdfDoc = null;
                pageNum = 1;
                pageIsRendering = false,
                    pageNumIsPending = null;
                scale = 1.1;
            
                canvas = document.getElementById('the-canvas');
                ctx = canvas.getContext('2d');
            
                ctx.font = "20px Times New Roman";
                ctx.textAlign = "center";
                ctx.fillText("Конвертация файла в PDF...", canvas.width / 2, canvas.height / 2);

                Promise.all([
                    import('pdfjs-dist'),
                    import('pdfjs-dist/build/pdf.worker.entry')
                ])
                    .then(([pdfjsLib]) => pdfjsLib.getDocument(href).promise)
                    .then(pdfDoc_ => {
                        pdfDoc = pdfDoc_;
            
                        $('#page-count')[0].textContent = pdfDoc.numPages;
                        renderPage(pageNum);
                    })
                    .catch(() => {
                        ctx.clearRect(0, 0, canvas.width, canvas.height);
                        ctx.fillText("Не удалось загрузить PDF", canvas.width / 2, canvas.height / 2);
                    });
            
                $('#prev-page').click(showPrevPage);
                $('#next-page').click(showNextPage);
            }
            
            $('#showAllVerdicts').click(toggleAllVerdicts);
        
        // function for automatic reload page after checking:
        let reloaded = true
        
        function checkStatus(end_check_function){
            let request = new XMLHttpRequest();
                const check_id = window.location.pathname.substr(window.location.pathname.lastIndexOf('/') + 1);
                request.open('GET', '/api/results/ready/' + check_id, true);
                request.onreadystatechange = function () {
                    if (request.readyState === XMLHttpRequest.DONE) {
                        if (request.status === 200) {
                            let response = JSON.parse(request.responseText);
                            console.log(response.is_ended)
                            if (response.is_ended && reloaded) {
                                end_check_function();
                                return;
                            } else {
                                reloaded = false
                                if (response.is_ended) {
                                    window.location.href = '/results/' + check_id;
                                }
                            }
                        } else {
                            console.error('Request failed:', request.status);
                            end_check_function();
                        }
                    }
                };
                request.send();
        }

        function recheckStatus() {
            const intervalId = setInterval(() => {
                checkStatus(() => {clearInterval(intervalId)});
            }, 10000);
        }
        
        checkStatus(() => {});
        recheckStatus()
    }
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
        }).catch(err => {
            showLoadError("Диагностика", err);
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
        }).catch(err => {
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

$(() => new DataTable('#results_table', {
    sort: 'index', details: row => row._detail || '',
    filters: [{ field: 'result', label: 'Результат', values: ['Пройдена', 'Не пройдена', 'Частично пройдена'].map(value => [value, value]) }],
    columns: [{ field: 'result', formatter: value => badge(value, value === 'Пройдена' ? 'success' : value === 'Не пройдена' ? 'danger' : 'warning') }]
}));
