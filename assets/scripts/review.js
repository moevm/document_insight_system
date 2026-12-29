import './review-layout';
import {ContinuousPdfReader} from './pdf-reader';
import * as pdfjsLib from 'pdfjs-dist';
import pdfjsWorker from 'pdfjs-dist/build/pdf.worker.entry';

const $id = id => document.getElementById(id);
function rowState(row) {
    if (row.draft_only || row.workflow_state === 'review') return 'deferred';
    if (row.workflow_state === 'todo') return 'suggested';
    return row.status;
}

function node(tag, className, text) {
    const result = document.createElement(tag);
    if (className) result.className = className;
    if (text !== undefined) result.textContent = text;
    return result;
}

async function jsonRequest(url, options = {}) {
    const response = await fetch(url, {credentials: 'same-origin', ...options});
    const type = response.headers.get('content-type') || '';
    if (!type.includes('application/json')) throw new Error('Сессия завершилась или сервер недоступен. Обновите страницу.');
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `Ошибка сервера (${response.status}).`);
    return data;
}

document.addEventListener('DOMContentLoaded', () => {
    const root = $id('review-app');
    if (!root) return;
    const base = `/reviews/api/${root.dataset.checkId}`;
    const state = {rows: [], selected: null, page: 1, pdf: null, bundle: null, layer: 'teacher',
        annotating: false, locating: false, dirty: false, busy: false, rendering: true};
    let autosaveTimer = null;
    let savePromise = null;
    let exiting = false;
    let reader = null;
    let pointerStage = null;
    let pointerStart = null;
    let draftBox = null;
    const expandedGroups = new Set();
    let responseDraft = null;
    const responseDrafts = new Map();
    const workflowLabel = {todo:'Требует исправления', review:'На проверке', accepted:'Принято преподавателем'};

    async function changeWorkflow(action, comment = '') {
        const row = state.selected;
        if (!row || state.busy) return;
        state.busy = true;
        document.querySelectorAll('.review-workflow button, .review-workflow textarea').forEach(input => { input.disabled = true; });
        try {
            await jsonRequest(`${base}/notes/${row.id}/workflow`, {method:'POST',
                headers:{'Content-Type':'application/json', 'X-Review-CSRF':state.bundle.csrf},
                body:JSON.stringify({version:state.bundle.version, revision:row.workflow_revision, action, comment,
                    page:responseDraft?.page || null, rect:responseDraft?.rect || null})});
            const data = await jsonRequest(base);
            state.bundle = data; state.rows = data.rows;
            responseDrafts.delete(row.id); responseDraft = null;
            selectRow(state.rows.find(item => item.id === row.id), {force:true, navigate:false});
            notice(action === 'submit' ? 'Исправление отправлено преподавателю.' : action === 'accept'
                ? 'Исправление принято.' : 'Замечание возвращено на доработку.');
        } catch (error) { notice(error.message); }
        finally { state.busy = false; renderWorkflowDetail(); renderTable(); }
    }

    function renderWorkflow(container, row) {
        if (row.source !== 'manual' || !row.workflow_state || row.draft_only) return;
        const section = node('section', 'review-workflow');
        section.append(node('strong', `workflow-label workflow-${row.workflow_state}`, workflowLabel[row.workflow_state]));
        if (row.origin_check_id && !row.page) section.append(node('p', 'workflow-hint',
            'Исходный фрагмент не найден. Покажите замену или поясните, что изменено.'));
        if (row.suggested_location && state.bundle.workflow_writable) {
            const proposal = node('button', 'review-page-link', state.bundle.can_respond
                ? 'Использовать найденное место замены' : 'Показать возможное место замены');
            proposal.type = 'button';
            proposal.addEventListener('click', () => {
                selectRow({...row, ...row.suggested_location});
                if (state.bundle.can_respond) {
                    responseDraft = {...responseDraft, ...row.suggested_location, dirty:true};
                    responseDrafts.set(row.id, responseDraft); renderWorkflowDetail(); renderMarkers();
                }
            });
            section.append(node('small', 'workflow-hint', 'Предположение по соседнему тексту — проверьте соответствие.'), proposal);
        }
        if (row.student_response) {
            section.append(node('p', 'workflow-response', row.student_response.comment || 'Студент сообщил об исправлении.'));
        }
        const last = row.thread_events?.at(-1);
        if (last?.action === 'return' && last.comment) section.append(node('p', 'workflow-feedback', `Преподаватель: ${last.comment}`));
        if (!state.bundle.workflow_writable) section.append(node('small', 'review-muted', 'Ответы и принятие доступны в последней версии работы.'));
        const canRespond = state.bundle.can_respond && state.bundle.workflow_writable && row.workflow_state !== 'accepted';
        const canDecide = editable(row) && state.bundle.workflow_writable && ['review','accepted'].includes(row.workflow_state);
        if (canRespond || canDecide) {
            const input = node('textarea', 'workflow-input'); input.rows = 2; input.maxLength = 4000;
            input.disabled = state.busy;
            input.setAttribute('aria-label', canRespond ? 'Что изменено' : 'Ответ студенту');
            input.placeholder = canRespond ? 'Что изменено — необязательно' : 'Ответ студенту — необязательно';
            input.value = canRespond ? responseDraft?.comment || '' : '';
            input.addEventListener('input', () => {
                if (canRespond) {
                    responseDraft = {...responseDraft, comment:input.value, dirty:true};
                    responseDrafts.set(row.id, responseDraft);
                    document.querySelectorAll('[data-student-response]').forEach(other => { if (other !== input) other.value = input.value; });
                }
            });
            if (canRespond) input.dataset.studentResponse = row.id;
            section.append(input);
            const actions = node('div', 'workflow-actions');
            const button = (label, action) => {
                const result = node('button', 'review-button', label); result.type = 'button'; result.disabled = state.busy;
                result.addEventListener('click', action); actions.append(result);
            };
            if (canRespond) {
                button('Указать исправление', () => setAnnotationMode(true, 'response'));
                button('Исправлено → на проверку', () => changeWorkflow('submit', responseDraft?.comment || ''));
                if (responseDraft?.page) {
                    const hint = node('small', 'workflow-hint', `Исправление: стр. ${responseDraft.page}`);
                    section.append(hint);
                    button('Убрать привязку', () => {
                        responseDraft = {...responseDraft, page:null, rect:null, dirty:true};
                        responseDrafts.set(row.id, responseDraft); renderWorkflowDetail(); renderMarkers();
                    });
                }
            } else {
                if (row.workflow_state === 'review') button('✓ Принять', () => changeWorkflow('accept', input.value));
                button('↩ Вернуть на доработку', () => changeWorkflow('return', input.value));
            }
            section.append(actions);
        }
        const history = node('details', 'workflow-history');
        history.append(node('summary', '', 'Было и история замечания'));
        const original = node('a', 'review-page-link', 'Открыть исходное замечание ↗');
        original.href = row.original_url; original.target = '_blank'; original.rel = 'noopener'; history.append(original);
        row.thread_events?.forEach(event => {
            const entry = node('p', '', `Версия ${event.number} · ${event.author}: ${{submit:'Отправлено на проверку', accept:'Принято', return:'Возвращено на доработку'}[event.action]}${event.comment ? ' — '+event.comment : ''}`);
            const link = node('a', 'review-page-link', 'Открыть версию');
            link.href = `/results/${event.check_id}#review=${row.id}${event.page ? '&page='+event.page : ''}`;
            link.target = '_blank'; link.rel = 'noopener'; entry.append(' ', link); history.append(entry);
        });
        section.append(history); container.append(section);
    }

    function renderWorkflowDetail() {
        let target = $id('review-workflow-detail');
        if (!target) { target = node('div'); target.id = 'review-workflow-detail'; $id('note-location').after(target); }
        target.replaceChildren();
        if (state.selected) renderWorkflow(target, state.selected);
    }

    function notice(text) {
        $id('review-error').hidden = !text;
        $id('review-error').textContent = text;
    }

    function setDirty(value) {
        state.dirty = value;
        $id('note-detail').classList.toggle('unsaved', value);
        clearTimeout(autosaveTimer);
        if (value) autosaveTimer = setTimeout(() => {
            if (state.dirty && $id('note-comment').value.trim() && editable(state.selected)) saveNote('confirmed').catch(() => {});
        }, 700);
    }


    function setAnnotationMode(active, locating = false) {
        const permitted = locating === 'response' ? state.bundle?.can_respond && state.bundle.workflow_writable : state.bundle?.can_review;
        if (!permitted || state.rendering || state.busy) active = false;
        state.annotating = active;
        state.locating = locating;
        $id('pdf-pages').classList.toggle('is-annotating', active);
        $id('annotate-pdf').setAttribute('aria-pressed', String(active));
        $id('pdf-hint').textContent = active
            ? 'Выделите область мышью или нажмите на нужное место. Esc — отмена выделения.'
            : 'Прокручивайте PDF или выберите замечание, чтобы перейти к ошибке.';
    }

    function editable(row) {
        return Boolean(state.bundle?.can_review && row?.source === 'manual' && !row.read_only);
    }

    function layerRows() {
        if (state.layer === 'teacher') return state.rows.filter(row => row.source === 'manual');
        if (state.layer === 'auto') return state.rows.filter(row => row.source !== 'manual');
        return [];
    }

    function setLayer(layer) {
        state.layer = layer;
        $id('review-filter').hidden = layer !== 'teacher';
        document.querySelectorAll('[name="review-layer"]').forEach(input => { input.checked = input.value === layer; });
        if ($id('student-auto-details')) $id('student-auto-details').checked = layer === 'auto';
        if ($id('student-auto-hint')) $id('student-auto-hint').textContent = layer === 'auto' ? 'Подробные замечания автопроверки и подсветка включены.' : 'Подробные замечания и подсветка выключены. Включите их при необходимости.';
        state.selected = null;
        $id('note-detail').hidden = true;
        $id('pdf-note-card')?.remove();
        renderTable();
    }

    function visibleRows(rows) {
        const search = $id('review-search').value.trim().toLocaleLowerCase();
        const status = $id('review-filter').value;
        const onlyThisPage = $id('only-this-page').checked;
        return rows.filter(row => {
            if (state.layer === 'teacher' && status !== 'all') {
                const matches = row.workflow_state === status || row.status === status
                    || (status === 'draft' && row.draft_only)
                    || (status === 'published' && !row.draft_only && row.status !== 'dismissed');
                if (!matches) return false;
            }
            if (onlyThisPage && row.page !== state.page && !row.pages?.includes(state.page)
                && !row.candidate_locations?.some(place => place.page === state.page)) return false;
            if (!search) return true;
            const text = `${row.title} ${row.message} ${row.comment} ${row.detail || ''}`;
            return text.toLocaleLowerCase().includes(search);
        });
    }

    function brief(row) {
        const fact = (row.message || '').match(/([^:."\n]+): ожидалось "([^"]+)", фактически "([^"]+)"/);
        if (fact) return row.summary || `Нужно: ${fact[2]}. Сейчас: ${fact[3]}.`;
        return row.comment || row.summary || row.message || row.title;
    }

    function decisionButton(status, symbol, label) {
        const button = node('button', `decision-icon decision-${status}`, symbol);
        button.type = 'button';
        button.title = label;
        button.setAttribute('aria-label', label);
        button.setAttribute('aria-pressed', String(state.selected?.status === status));
        button.disabled = state.busy;
        button.addEventListener('click', event => { event.stopPropagation(); saveNote(status).catch(() => {}); });
        return button;
    }

    function renderPopover() {
        const previous = $id('pdf-note-card');
        const row = state.selected;
        const canEdit = editable(row);
        if (row?.origin_check_id && !row.page) { previous?.remove(); return; }
        if (!row || state.rendering || state.annotating || !reader?.ready(row.page || state.page)) {
            if (previous) previous.remove();
            return;
        }
        const key = JSON.stringify([row.id, row.revision, row.workflow_revision, row.status, state.busy, row.page || state.page, row.rect]);
        if (previous?.dataset.editorKey === key) {
            const input = $id('pdf-comment-input');
            if (input && input.value !== $id('note-comment').value) input.value = $id('note-comment').value;
            previous.classList.toggle('unsaved', state.dirty);
            positionPopover(previous, row);
            return;
        }
        const oldInput = $id('pdf-comment-input');
        const editing = oldInput && document.activeElement === oldInput;
        const selection = editing ? [oldInput.selectionStart, oldInput.selectionEnd, oldInput.scrollTop] : null;
        if (previous) previous.remove();
        const card = node('section', 'pdf-note-card');
        card.id = 'pdf-note-card';
        card.dataset.editorKey = key;
        card.setAttribute('aria-label', 'Замечание на PDF');
        card.setAttribute('aria-busy', String(state.busy));
        const heading = node('div', 'pdf-note-heading');
        heading.append(node('strong', '', row.title));
        const close = node('button', 'popover-close', '×');
        close.type = 'button'; close.title = 'Закрыть'; close.setAttribute('aria-label', 'Закрыть карточку на PDF');
        close.addEventListener('click', closeNote);
        heading.append(close); card.append(heading);
        const description = node('p', 'pdf-note-description', brief(row));
        description.title = brief(row);
        if (row.id !== 'draft' && (!canEdit || row.source !== 'manual')) card.append(description);
        if (!canEdit && row.comment && row.comment !== brief(row)) card.append(node('p', 'pdf-note-comment', row.comment));
        if (!row.rect) card.append(node('small', 'pdf-note-location', row.page
            ? 'К странице: точный фрагмент не определён.' : 'Ко всей работе: место не определено.'));
        if (canEdit) {
            const label = node('label', 'pdf-comment-label', 'Комментарий студенту');
            const input = node('textarea', 'pdf-comment-input');
            input.id = 'pdf-comment-input';
            input.rows = 2;
            input.maxLength = 6000;
            input.required = row.source === 'manual';
            input.placeholder = row.source === 'manual' ? 'Кратко: что нужно исправить…' : 'Дополнительный комментарий…';
            input.value = $id('note-comment').value;
            input.disabled = false;
            input.addEventListener('input', () => {
                input.setCustomValidity('');
                $id('note-comment').value = input.value;
                setDirty(true);
                card.classList.add('unsaved');
                card.querySelector('.pdf-comment-hint').textContent = 'Не сохранено · Ctrl+Enter — сохранить';
            });
            input.addEventListener('keydown', event => {
                if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                    event.preventDefault();
                    saveNote(row.status === 'resolved' ? 'resolved' : 'confirmed').catch(() => {});
                }
            });
            label.append(input); card.append(label);
            card.classList.toggle('unsaved', state.dirty);
            const actions = node('div', 'pdf-note-decisions');
            const save = decisionButton('confirmed', 'Сохранить', 'Сохранить комментарий');
            save.classList.add('comment-save');
            actions.append(save);
            if (row.id !== 'draft') actions.append(decisionButton('dismissed', '×', 'Убрать замечание'));
            if (row.id !== 'draft') {
                const link = node('button', 'review-text-button', '↗');
                link.type = 'button'; link.title = 'Скопировать ссылку на комментарий'; link.setAttribute('aria-label', link.title);
                link.addEventListener('click', copyNoteLink); actions.append(link);
            }
            card.append(actions);
            const hint = node('small', 'pdf-comment-hint', state.dirty ? 'Не сохранено · Ctrl+Enter — сохранить' : 'Ctrl+Enter — сохранить');
            card.append(hint);
        } else card.append(node('small', 'pdf-note-location', row.source === 'manual' ? 'Комментарий преподавателя' : 'Результат автопроверки · только просмотр'));
        renderWorkflow(card, row);
        const stage = reader.stage(row.page || state.page);
        stage.append(card);
        positionPopover(card, row);
        if (editing && selection) {
            const input = $id('pdf-comment-input');
            if (input && !input.disabled) {
                input.focus({preventScroll: true});
                input.setSelectionRange(selection[0], selection[1]);
                input.scrollTop = selection[2];
            }
        }
    }

    function positionPopover(card, row) {
        const stage = reader.stage(row.page || state.page);
        const width = Math.min(320, stage.clientWidth - 20);
        card.style.width = `${width}px`;
        const rect = row.rect || [0.04, 0.02, 0.9, 0.02];
        card.style.left = `${Math.max(10, Math.min(rect[0] * stage.clientWidth, stage.clientWidth - width - 10))}px`;
        let top = rect[3] * stage.clientHeight + 12;
        if (top + card.offsetHeight > stage.clientHeight - 10) top = Math.max(10, rect[1] * stage.clientHeight - card.offsetHeight - 12);
        card.style.top = `${top}px`;
    }

    function closeNote() {
        if (state.busy && !savePromise) return;
        if (state.dirty || state.busy) {
            (async () => { if (savePromise) await savePromise; if (state.dirty && $id('note-comment').value.trim()) await saveNote('confirmed'); setDirty(false); closeNote(); })().catch(error => notice(error.message));
            return;
        }
        state.selected = null;
        setDirty(false);
        setAnnotationMode(false);
        $id('note-detail').hidden = true;
        history.replaceState(null, '', location.pathname);
        renderTable();
    }

    function renderAutomaticGroups(body, rows) {
        const groups = new Map();
        rows.forEach(row => {
            const key = JSON.stringify([row.type_id, row.title, row.summary]);
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key).push(row);
        });
        groups.forEach((items, key) => {
            const tr = node('tr', 'review-row review-row-suggested');
            const cell = node('td'); cell.colSpan = 3;
            const details = node('details', 'review-issue-group');
            details.open = expandedGroups.has(key) || items.some(item => item.id === state.selected?.id);
            details.addEventListener('toggle', () => {
                if (details.open) expandedGroups.add(key); else expandedGroups.delete(key);
            });
            const summary = node('summary');
            summary.append(node('strong', '', items[0].title), node('span', 'review-group-count', ` · ${items.length}`));
            details.append(summary, node('p', 'review-group-summary', brief(items[0])));
            const list = node('ul', 'review-instance-list');
            items.forEach(row => {
                const item = node('li', state.selected?.id === row.id ? 'selected' : '');
                item.dataset.noteId = row.id;
                const text = row.detail || row.anchor_text || row.message || row.title;
                const open = node('button', 'review-instance-open', text);
                open.type = 'button';
                open.addEventListener('click', () => selectRow(row));
                item.append(open);
                if (row.page) {
                    const link = node('button', 'review-page-link', `стр. ${row.page}`);
                    link.type = 'button'; link.addEventListener('click', () => selectRow(row)); item.append(link);
                } else if (row.candidate_locations?.length) {
                    item.append(node('small', 'review-muted', 'Несколько совпадений — выберите место:'));
                    row.candidate_locations.forEach((place, index) => {
                        const link = node('button', 'review-page-link', `стр. ${place.page} · ${index + 1}`);
                        link.type = 'button';
                        link.addEventListener('click', () => selectRow({...row, ...place, pages: [place.page]}));
                        item.append(link);
                    });
                } else item.append(node('small', 'review-muted', 'Место в PDF не определено'));
                list.append(item);
            });
            details.append(list); cell.append(details); tr.append(cell); body.append(tr);
        });
    }

    function renderTable() {
        const body = $id('issues-body');
        body.replaceChildren();
        const currentLayer = layerRows();
        const rows = visibleRows(currentLayer);
        renderAutomaticGroups(body, rows.filter(row => row.source === 'auto'));
        const manualRows = rows.filter(row => row.source !== 'auto');
        const accepted = manualRows.filter(row => row.workflow_state === 'accepted');
        manualRows.filter(row => row.workflow_state !== 'accepted').sort((a,b) =>
            Number(b.workflow_state === 'review') - Number(a.workflow_state === 'review') || Number(Boolean(a.page)) - Number(Boolean(b.page))).forEach(row => {
            const tr = node('tr', `review-row review-row-${rowState(row)}${state.selected?.id === row.id ? ' selected' : ''}`);
            tr.dataset.noteId = row.id;
            tr.setAttribute('aria-selected', String(state.selected?.id === row.id));
            const main = node('td');
            const open = node('button', 'review-row-title', row.title);
            open.type = 'button';
            open.addEventListener('click', () => selectRow(row));
            main.append(open, node('span', 'review-row-preview', brief(row)));
            if (row.workflow_state) main.append(node('small', `workflow-label workflow-${row.workflow_state}`, workflowLabel[row.workflow_state]));
            if (row.origin_check_id) {
                main.append(node('small', 'transfer-note', row.page ? `Перенесено из версии ${row.origin_number}` : 'Место в новой версии не найдено — нужна привязка'));
                const original = node('a', 'transfer-origin', 'Открыть прежнее место'); original.href = row.origin_url;
                main.append(original);
            }
            tr.tabIndex = 0;
            tr.setAttribute('aria-label', `Открыть замечание: ${row.title}`);
            tr.addEventListener('click', event => { if (!event.target.closest('button, a')) selectRow(row); });
            tr.addEventListener('keydown', event => { if (event.target === tr && ['Enter', ' '].includes(event.key)) { event.preventDefault(); selectRow(row); } });
            const place = node('td');
            if (row.page) {
                const page = node('button', 'review-page-link', `стр. ${row.page}`);
                page.type = 'button';
                page.addEventListener('click', () => selectRow(row));
                place.append(page);
                if ((row.pages || []).length > 1) place.append(node('small', '', `ещё ${row.pages.length - 1}`));
            } else place.append(node('span', 'review-muted', row.origin_check_id ? 'Без привязки' : 'Весь файл'));
            const status = node('td');
            const badge = node('span', `status-symbol ${rowState(row)}`, {suggested: '○', confirmed: '✓', dismissed: '×', deferred: '◷', resolved: '✓✓'}[row.status]);
            if (row.draft_only) badge.textContent = '◷';
            if (row.workflow_state && !row.draft_only) badge.textContent = {todo:'○', review:'◷', accepted:'✓'}[row.workflow_state];
            badge.title = row.source !== 'manual' ? 'Автопроверка' : row.draft_only ? 'Черновик преподавателя' : workflowLabel[row.workflow_state] || 'Комментарий преподавателя';
            badge.setAttribute('aria-label', badge.title);
            status.append(badge);
            tr.append(main, place, status);
            body.append(tr);
        });
        if (accepted.length) {
            const tr = node('tr'), cell = node('td'); cell.colSpan = 3;
            const details = node('details', 'review-issue-group');
            details.open = accepted.some(row => row.id === state.selected?.id);
            details.append(node('summary', '', `Принятые замечания · ${accepted.length}`));
            accepted.forEach(row => {
                const open = node('button', 'review-instance-open', row.comment || row.title);
                open.type = 'button'; open.addEventListener('click', () => selectRow(row)); details.append(open);
            });
            cell.append(details); tr.append(cell); body.append(tr);
        }
        $id('review-empty').hidden = rows.length !== 0 || state.layer !== 'auto';
        $id('issues-table').parentElement.hidden = rows.length === 0;
        const allClear = currentLayer.length === 0;
        $id('review-empty').classList.toggle('all-clear', allClear);
        $id('review-empty').textContent = state.layer === 'none' ? 'Замечания скрыты.'
            : allClear ? (state.layer === 'teacher' ? '' : 'Автопроверка не обнаружила замечаний.')
            : 'Замечаний с такими условиями нет.';
        $id('review-counts').textContent = state.layer === 'teacher'
            ? `Замечания преподавателя: ${currentLayer.filter(row => row.status !== 'dismissed').length}`
            : state.layer === 'auto' ? `Автопроверка: ${currentLayer.length} замечаний` : '';
        renderMarkers();
    }

    function positionBox(box, rect) {
        Object.assign(box.style, {left: `${rect[0] * 100}%`, top: `${rect[1] * 100}%`,
            width: `${(rect[2] - rect[0]) * 100}%`, height: `${(rect[3] - rect[1]) * 100}%`});
    }

    function renderMarkers() {
        if (!reader) return;
        const rowsByPage = new Map();
        for (let row of layerRows()) {
            if (row.id === state.selected?.id) {
                row = state.selected;
                if (responseDraft?.rect) row = {...row, rect: responseDraft.rect, page: responseDraft.page};
            } else if (row.status === 'dismissed' || row.workflow_state === 'accepted') {
                continue;
            }
            if (!row.rect) continue;
            if (!rowsByPage.has(row.page)) rowsByPage.set(row.page, []);
            rowsByPage.get(row.page).push(row);
        }
        for (const [page, entry] of reader.entries) {
            const layer = entry.layer;
            layer.replaceChildren();
            if (!entry.ready || state.rendering) continue;
            const rows = rowsByPage.get(page) || [];
            rows.forEach(row => {
                const mark = node('button', `pdf-mark ${rowState(row)}${state.selected?.id === row.id ? ' selected' : ''}`);
                mark.type = 'button';
                mark.dataset.noteId = row.id;
                mark.title = row.comment || row.title;
                mark.setAttribute('aria-label', `Комментарий: ${row.title}`);
                mark.append(node('span', 'pdf-mark-label', row.source === 'manual' ? 'Комментарий' : 'Замечание'));
                positionBox(mark, row.rect);
                mark.addEventListener('click', event => { event.stopPropagation(); selectRow(row); });
                layer.append(mark);
            });
            if (state.dirty && state.selected?.rect && state.selected.page === page) {
                const mark = node('div', 'pdf-mark draft');
                positionBox(mark, state.selected.rect);
                mark.append(node('span', 'pdf-mark-label', 'Не сохранено'));
                layer.append(mark);
            }
        }
        renderPopover();
    }

    function refreshLocation() {
        const row = state.selected;
        const target = $id('note-location');
        target.replaceChildren();
        const pages = [...new Set([row.page, ...(row.pages || [])].filter(Boolean))];
        if (!pages.length) target.append(node('span', 'review-muted', 'Замечание ко всему файлу. Страница не определена.'));
        else {
            target.append(node('span', 'review-muted', row.rect ? 'Область на PDF: ' : 'Страницы: '));
            pages.forEach(p => {
                const button = node('button', 'review-page-link', String(p));
                button.type = 'button';
                button.addEventListener('click', () => requestPage(p));
                target.append(button);
            });
        }
        $id('clear-anchor').hidden = !row.rect;
    }

    function defaultComment(row) {
        if (row.source !== 'manual' && (!row.comment || row.comment === row.summary || row.comment === row.message)) return '';
        return (row.comment || '').slice(0, 6000);
    }

    function selectRow(row, options = {}) {
        if (state.busy && !savePromise && !options.force) return false;
        if (!options.force && (state.dirty || state.busy)) {
            (async () => {
                if (savePromise) await savePromise;
                if (state.dirty && editable(state.selected) && $id('note-comment').value.trim()) await saveNote('confirmed');
                selectRow(row, {...options, force:true});
            })().catch(error => notice(error.message));
            return false;
        }
        setAnnotationMode(false);
        if (row.id !== state.selected?.id) responseDraft = responseDrafts.get(row.id) || null;
        state.selected = {...row, rect: row.rect ? [...row.rect] : null};
        if (!responseDraft) responseDraft = {comment:row.student_response?.comment || '', page:row.student_response?.page || null, rect:row.student_response?.rect || null};
        setDirty(false);
        $id('note-detail').hidden = false;
        $id('note-title').textContent = row.title;
        $id('note-message').textContent = row.message;
        $id('note-message').hidden = !row.message;
        $id('note-source').textContent = {auto: 'Автоматическая проверка', manual: 'Комментарий преподавателя', pdf: 'Комментарий из PDF'}[row.source];
        $id('note-form').hidden = !editable(row);
        $id('note-editor').hidden = !editable(row);
        $id('note-readonly-comment').hidden = editable(row);
        $id('note-readonly-comment').textContent = row.comment || row.message;
        $id('note-comment').value = defaultComment(row);
        $id('note-comment').required = row.source === 'manual';
        $id('note-comment').setCustomValidity('');
        $id('note-editor').open = false;
        $id('save-note').textContent = 'Сохранить';
        $id('resolve-note').hidden = !row.id || row.id === 'draft' || row.status !== 'confirmed';
        $id('dismiss-note').hidden = row.id === 'draft' || row.status === 'dismissed';
        $id('copy-note-link').hidden = row.id === 'draft' || !['confirmed', 'resolved'].includes(row.status);
        $id('note-author').textContent = row.author ? `${row.author} · ${new Date(row.updated_at).toLocaleString('ru-RU', {timeZone: 'Europe/Moscow'})}` : row.source === 'manual' ? 'Комментарий еще не опубликован' : 'Результат автоматической проверки';
        refreshLocation();
        renderWorkflowDetail();
        renderTable();
        if (row.page && options.navigate !== false) requestPage(row.page);
        if (row.id !== 'draft') {
            const params = new URLSearchParams({review: row.id});
            if (row.page) params.set('page', row.page);
            history.replaceState(null, '', `#${params}`);
        }
        return true;
    }

    function newNote() {
        if (state.busy) return false;
        if (state.rendering || !state.bundle?.can_review) return false;
        if (state.dirty || state.busy) {
            (async () => { if (savePromise) await savePromise; if (state.dirty && $id('note-comment').value.trim()) await saveNote('confirmed'); setDirty(false); newNote(); })().catch(error => notice(error.message));
            return false;
        }
        setLayer('teacher');
        selectRow({client_id: crypto.randomUUID(), id: 'draft', title: 'Комментарий преподавателя', source: 'manual', message: '', comment: '',
            status: 'confirmed', severity: 2, page: state.page, pages: [state.page], rect: null, revision: 0}, {force: true, navigate: false});
        $id('note-comment').value = '';
        setDirty(true);
        renderPopover();
        $id('pdf-comment-input')?.focus({preventScroll: true});
        requestPage(state.page);
        return true;
    }

    function saveNote(status) {
        if (savePromise) return savePromise;
        savePromise = performSaveNote(status).finally(() => { savePromise = null; });
        return savePromise;
    }

    async function performSaveNote(status) {
        const row = state.selected;
        if (!row || state.busy || !editable(row)) return;
        const typedComment = $id('note-comment').value.trim();
        const comment = typedComment || (row.source !== 'manual' ? row.summary || row.message || row.title : '');
        if (!comment && status !== 'dismissed') {
            const input = $id('pdf-comment-input') || $id('note-comment');
            input.setCustomValidity('Введите комментарий.');
            input.reportValidity();
            return;
        }
        const payload = {client_id: row.client_id, version: state.bundle.version, revision: row.revision, title: row.id === 'draft' ? (comment.split('\n')[0].slice(0, 80) || row.title) : row.title,
            comment: comment || 'Отклонено преподавателем.', severity: row.severity || 2,
            category: row.category || 'Другое', status, page: row.page, rect: row.rect};
        state.busy = true;
        setAnnotationMode(false);
        renderPopover();
        $id('annotate-pdf').disabled = true;
        $id('note-form').querySelectorAll('button, select').forEach(el => { el.disabled = true; });
        try {
            const creating = row.id === 'draft';
            const response = await jsonRequest(creating ? `${base}/notes` : `${base}/notes/${row.id}`, {
                method: creating ? 'POST' : 'PATCH',
                headers: {'Content-Type': 'application/json', 'X-Review-CSRF': state.bundle.csrf},
                body: JSON.stringify(payload),
            });
            const index = state.rows.findIndex(r => r.id === response.row.id);
            if (index >= 0) state.rows[index] = response.row; else state.rows.unshift(response.row);
            const changedDuringSave = $id('note-comment').value.trim() !== typedComment;
            state.selected = {...state.selected, id: response.row.id, revision: response.row.revision};
            if (changedDuringSave) setDirty(true);
            else {
                setDirty(false);
                selectRow(response.row, {force: true, navigate: false});
            }
            $id('review-save-status').textContent = 'Черновик сохранён';
            notice(status === 'dismissed' ? 'Замечание убрано из черновика. Изменение будет опубликовано при выходе.' : 'Черновик сохранён. Публикация — при выходе со страницы или по кнопке «Опубликовать замечания».');
        } catch (error) { notice(error.message); throw error; }
        finally {
            state.busy = false;
            $id('annotate-pdf').disabled = state.rendering;
            $id('note-form').querySelectorAll('button, select').forEach(el => { el.disabled = false; });
            renderTable();
        }
    }

    function requestPage(page) {
        if (!reader) return;
        setAnnotationMode(false);
        const rect = Number(page) === state.selected?.page ? state.selected.rect : null;
        reader.goTo(page, rect);
    }

    function point(event) {
        const bounds = pointerStage.getBoundingClientRect();
        return [Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
            Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height))];
    }

    $id('pdf-pages').addEventListener('pointerdown', event => {
        if (!state.annotating || state.rendering || state.busy || event.button !== 0) return;
        const stage = event.target.closest('.pdf-page');
        if (!stage || !reader.ready(Number(stage.dataset.page))) return;
        pointerStage = stage;
        reader.setPage(Number(stage.dataset.page));
        state.page = Number(stage.dataset.page);
        event.preventDefault();
        pointerStart = point(event);
        pointerStage.setPointerCapture(event.pointerId);
        draftBox = node('div', 'pdf-mark draft');
        reader.layer(state.page).append(draftBox);
    });
    $id('pdf-pages').addEventListener('pointermove', event => {
        if (!pointerStart || !draftBox) return;
        const end = point(event);
        positionBox(draftBox, [Math.min(pointerStart[0], end[0]), Math.min(pointerStart[1], end[1]),
            Math.max(pointerStart[0], end[0]), Math.max(pointerStart[1], end[1])]);
    });
    $id('pdf-pages').addEventListener('pointerup', event => {
        if (!pointerStart) return;
        state.page = Number(pointerStage.dataset.page);
        const end = point(event);
        const start = pointerStart;
        pointerStart = null;
        if (draftBox) draftBox.remove();
        draftBox = null;
        const responsePlacement = state.locating === 'response';
        if (!state.locating && !newNote()) { setAnnotationMode(false); return; }
        let rect = [Math.min(start[0], end[0]), Math.min(start[1], end[1]), Math.max(start[0], end[0]), Math.max(start[1], end[1])];
        if (rect[2] - rect[0] < 0.01 || rect[3] - rect[1] < 0.01) {
            const x = Math.min(start[0], 0.87), y = Math.min(start[1], 0.95);
            rect = [x, y, x + 0.12, y + 0.04];
        }
        if (responsePlacement) {
            responseDraft = {...responseDraft, page:state.page, rect, dirty:true};
            responseDrafts.set(state.selected.id, responseDraft);
            state.selected = {...state.selected, page:state.page, rect};
            setAnnotationMode(false); renderWorkflowDetail(); renderMarkers(); requestPage(state.page); return;
        }
        state.selected.rect = rect;
        state.selected.page = state.page;
        setAnnotationMode(false);
        setDirty(true);
        refreshLocation();
        renderMarkers();
        requestPage(state.page);
    });
    function cancelPointer() {
        pointerStart = null;
        if (draftBox) draftBox.remove();
        draftBox = null;
        setAnnotationMode(false);
    }
    $id('pdf-pages').addEventListener('pointercancel', cancelPointer);
    document.addEventListener('keydown', event => { if (event.key === 'Escape') cancelPointer(); });

    $id('annotate-pdf').addEventListener('click', () => setAnnotationMode(!state.annotating));

    $id('locate-note').addEventListener('click', () => setAnnotationMode(true, true));
    $id('clear-anchor').addEventListener('click', () => { state.selected.rect = null; setDirty(true); refreshLocation(); renderMarkers(); });
    $id('note-form').addEventListener('input', () => {
        setDirty(true);
        const input = $id('pdf-comment-input');
        if (input) input.value = $id('note-comment').value;
        $id('pdf-note-card')?.classList.add('unsaved');
    });
    $id('note-form').addEventListener('submit', event => { event.preventDefault(); saveNote('confirmed').catch(() => {}); });
    $id('resolve-note').addEventListener('click', () => state.selected?.draft_only ? saveNote('resolved').catch(() => {}) : changeWorkflow('accept'));
    $id('dismiss-note').addEventListener('click', () => saveNote('dismissed').catch(() => {}));
    $id('close-detail').addEventListener('click', closeNote);
    $id('pdf-zoom').addEventListener('change', () => { cancelPointer(); reader?.resize(); });
    ['review-search', 'review-filter', 'only-this-page'].forEach(id => $id(id).addEventListener('input', renderTable));
    function pendingPayload() {
        const row = state.selected;
        if (!state.dirty || !editable(row) || !$id('note-comment').value.trim()) return null;
        const comment = $id('note-comment').value.trim();
        return {id: row.id === 'draft' ? undefined : row.id, client_id: row.client_id, revision: row.revision,
            title: row.id === 'draft' ? comment.split('\n')[0].slice(0,80) : row.title,
            comment, severity: row.severity || 2, status: 'confirmed', page: row.page, rect: row.rect};
    }

    async function flushAndPublish(publish) {
        clearTimeout(autosaveTimer);
        if (savePromise) await savePromise;
        while (state.dirty && editable(state.selected) && $id('note-comment').value.trim()) await saveNote('confirmed');
        const response = await jsonRequest(`${base}/leave`, {method:'POST',
            headers:{'Content-Type':'application/json','X-Review-CSRF':state.bundle.csrf},
            body:JSON.stringify({version:state.bundle.version,publish})});
        $id('review-save-status').textContent = publish ? 'Замечания опубликованы' : 'Черновики сохранены';
        if (publish) {
            const data = await jsonRequest(base);
            state.rows = data.rows; state.bundle = data;
            if (state.selected) {
                const current = state.rows.find(row => row.id === state.selected.id);
                if (current) selectRow(current, {force:true,navigate:false});
            }
        }
        return response;
    }

    document.querySelectorAll('[name="review-layer"]').forEach(input => input.addEventListener('change', async () => {
        try { if (savePromise) await savePromise; if (state.dirty && editable(state.selected)) await saveNote('confirmed'); setLayer(input.value); }
        catch (error) { notice(error.message); }
    }));
    $id('student-auto-details')?.addEventListener('change', event => setLayer(event.target.checked ? 'auto' : 'teacher'));
    const exitCheckbox = $id('publish-on-exit');
    const preferenceKey = `review-publish-on-exit:${root.dataset.user}`;
    if (exitCheckbox) {
        try { exitCheckbox.checked = localStorage.getItem(preferenceKey) !== 'false'; } catch (_) {}
        exitCheckbox.addEventListener('change', () => { try { localStorage.setItem(preferenceKey, String(exitCheckbox.checked)); } catch (_) {} });
    }
    $id('save-comments')?.addEventListener('click', () => flushAndPublish(false).catch(error => notice(error.message)));
    $id('publish-comments')?.addEventListener('click', () => flushAndPublish(true).then(() => notice('Замечания опубликованы для студента.')).catch(error => notice(error.message)));
    const switchAccountForm = $id('switch-account-form');
    switchAccountForm?.addEventListener('submit', async event => {
        if (!state.bundle?.can_review || exiting) return;
        event.preventDefault();
        const button = switchAccountForm.querySelector('button');
        if (button.disabled) return;
        button.disabled = true;
        try {
            await flushAndPublish(Boolean(exitCheckbox?.checked));
            exiting = true;
            switchAccountForm.requestSubmit();
        } catch (error) {
            notice('Не удалось завершить сохранение: ' + error.message);
        } finally {
            button.disabled = false;
        }
    });
    document.addEventListener('click', async event => {
        const link = event.target.closest('a[href]');
        if (!link || !state.bundle?.can_review || link.target || link.download || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
        const url = new URL(link.href, location.href);
        if (url.origin !== location.origin || url.pathname === location.pathname) return;
        event.preventDefault();
        try {
            await flushAndPublish(Boolean(exitCheckbox?.checked));
            exiting = true;
            location.assign(url.href);
        } catch (error) { notice('Не удалось завершить сохранение: ' + error.message); }
    });
    window.addEventListener('pagehide', () => {
        if (!state.bundle?.can_review || exiting) return;
        const body = JSON.stringify({csrf:state.bundle.csrf,version:state.bundle.version,
            publish:Boolean(exitCheckbox?.checked),pending:pendingPayload()});
        navigator.sendBeacon(`${base}/leave`, new Blob([body], {type:'application/json'}));
    });
    window.addEventListener('beforeunload', event => {
        if (!exiting && (state.dirty || state.busy || [...responseDrafts.values()].some(draft => draft.dirty))) { event.preventDefault(); event.returnValue = ''; }
    });

    async function copyNoteLink() {
        const url = new URL(location.pathname, location.origin);
        url.hash = new URLSearchParams({review: state.selected.id, ...(state.selected.page ? {page: state.selected.page} : {})}).toString();
        try { await navigator.clipboard.writeText(url.toString()); notice('Ссылка скопирована. Она откроет комментарий после входа студента.'); }
        catch (_) { notice(`Ссылка на замечание: ${url}`); }
    }
    $id('copy-note-link').addEventListener('click', copyNoteLink);

    function followHash() {
        if (!state.bundle) return;
        const params = new URLSearchParams(location.hash.slice(1));
        const id = params.get('review');
        if (id) {
            const row = state.rows.find(r => r.id === id);
            if (row) { setLayer(row.source === 'manual' ? 'teacher' : 'auto'); selectRow(row); return; }
            notice('Замечание не опубликовано, относится к прежнему PDF или недоступно вашей учетной записи.');
        }
        requestPage(Number(params.get('page')) || 1);
    }
    window.addEventListener('hashchange', followHash);
    document.addEventListener('click', event => {
        const link = event.target.closest('a[href]');
        if (!link || !state.pdf) return;
        const url = new URL(link.href, location.href);
        if (url.origin === location.origin && url.pathname === root.dataset.pdfUrl && url.hash.startsWith('#page=')) {
            event.preventDefault();
            requestPage(new URLSearchParams(url.hash.slice(1)).get('page'));
        }
    });
    let resizeTimer;
    let lastWidth = 0;
    new ResizeObserver(entries => {
        const width = Math.round(entries[0].contentRect.width);
        if (Math.abs(width - lastWidth) < 2) return;
        lastWidth = width;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => { if (reader && $id('pdf-zoom').value === 'fit') { cancelPointer(); reader.resize(); } }, 200);
    }).observe($id('pdf-scroll'));

    document.querySelectorAll('.pdf-download-menu a').forEach(link => link.addEventListener('click', async event => {
        event.preventDefault();
        try {
            if (state.bundle?.can_review) await flushAndPublish(false);
            const response = await fetch(link.href, {credentials: 'same-origin'});
            if (!response.ok) throw new Error('Не удалось выгрузить PDF. Попробуйте ещё раз.');
            const url = URL.createObjectURL(await response.blob());
            const download = document.createElement('a'); download.href = url;
            download.download = document.getElementById('results_title').textContent.replace(/\.[^.]+$/, '') + (link.href.includes('comments') ? '-comments.pdf' : '.pdf');
            download.click(); setTimeout(() => URL.revokeObjectURL(url), 60000);
            link.closest('details').open = false;
        } catch (error) { notice(error.message); }
    }));
    async function init() {
        try {
            pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjsWorker;
            const [bundleResult, pdfResult] = await Promise.allSettled([
                jsonRequest(base), pdfjsLib.getDocument(root.dataset.pdfUrl).promise,
            ]);
            if (pdfResult.status === 'rejected') throw pdfResult.reason;
            const pdf = pdfResult.value;
            state.pdf = pdf;
            reader = new ContinuousPdfReader($id('pdf-pages'), pdf, {
                zoom: () => $id('pdf-zoom').value,
                onRender: renderMarkers,
                onError: error => notice(error.message),
                onPageChange: page => {
                    state.page = page;
                    if (state.bundle && $id('only-this-page').checked) renderTable();
                    else renderPopover();
                },
            });
            await reader.mount();
            state.rendering = false;
            $id('pdf-loading').hidden = true;
            if (bundleResult.status === 'rejected') {
                notice(bundleResult.reason.message);
                ['annotate-pdf'].forEach(id => { $id(id).hidden = true; });
                ['review-search', 'review-filter', 'only-this-page'].forEach(id => { $id(id).disabled = true; });
                $id('review-list-description').textContent = 'Модуль рецензирования недоступен. PDF можно просматривать.';
                $id('review-counts').textContent = 'Замечания не загружены';
                const cell = node('td', '', 'Не удалось загрузить замечания. Обновите страницу позже.');
                cell.colSpan = 3;
                const row = node('tr');
                row.append(cell);
                $id('issues-body').replaceChildren(row);
                requestPage(Number(new URLSearchParams(location.hash.slice(1)).get('page')) || 1);
                return;
            }
            const bundle = bundleResult.value;
            state.bundle = bundle;
            state.rows = bundle.rows;
            state.pdf = pdf;
            $id('review-list-description').textContent = bundle.can_review
                ? 'Добавьте замечание по содержанию прямо на PDF. Автопроверка доступна отдельно.' : 'Откройте замечание, чтобы увидеть место и пояснение.';
            $id('annotate-pdf').hidden = !bundle.can_review;

            $id('review-filter').hidden = !bundle.can_review;
            if (!bundle.can_review) $id('review-filter').querySelectorAll('[value="suggested"], [value="dismissed"], [value="deferred"]').forEach(el => el.remove());
            if (bundle.outdated_count) notice(`${bundle.outdated_count} замечаний относятся к прежнему PDF и не перенесены на новый документ.`);
            renderTable();
            followHash();
        } catch (error) { notice(error.message); $id('pdf-loading').textContent = 'Не удалось загрузить документ и замечания.'; }
    }
    init();
});
