document.addEventListener('DOMContentLoaded', () => {
    const layout = document.getElementById('review-layout');
    const handle = document.getElementById('review-splitter');
    if (!layout || !handle) return;
    const key = 'dis-panels-v3:' + document.getElementById('review-app').dataset.user;
    let settings = {};
    try { const value = JSON.parse(localStorage.getItem(key)); if (value && typeof value === 'object') settings = value; } catch (_) {}
    const save = () => { try { localStorage.setItem(key, JSON.stringify(settings)); } catch (_) {} };
    const panels = [...layout.querySelectorAll('.pdf-panel, .review-sidebar')];
    function width(sidebar) {
        const available = layout.getBoundingClientRect().width || 1200;
        const right = Math.max(300, Math.min(available - 300, sidebar));
        layout.style.setProperty('--pdf-width', Math.max(280, available - right - 12) + 'px');
        handle.setAttribute('aria-valuenow', Math.round((available - right - 12) / available * 100));
        return right;
    }
    function autoHeight(index) {
        const shell = layout.closest('.review-shell');
        const top = layout.getBoundingClientRect().top + (shell?.scrollTop || 0);
        const available = Math.max(360, window.innerHeight - top - 38);
        return index === 0 ? available : Math.min(available, 820);
    }
    function height(panel, index, value) {
        const pixels = Math.max(280, Math.min(6000, value));
        panel.style.height = pixels + 'px';
        panel.querySelector('.panel-height-handle')?.setAttribute('aria-valuenow', Math.round(pixels));
        return pixels;
    }
    function refresh() {
        width(Number.isFinite(settings.sidebar) ? settings.sidebar : 440);
        panels.forEach((panel, index) => height(panel, index, Number.isFinite(settings['height'+index]) ? settings['height'+index] : autoHeight(index)));
    }
    function drag(control, move, finish) {
        control.addEventListener('pointerdown', event => {
            if (event.button !== 0) return;
            event.preventDefault(); control.setPointerCapture(event.pointerId); layout.classList.add('resizing');
        });
        control.addEventListener('pointermove', event => { if (control.hasPointerCapture(event.pointerId)) move(event); });
        const stop = () => { layout.classList.remove('resizing'); finish(); save(); };
        control.addEventListener('lostpointercapture', stop);
    }
    drag(handle, event => {
        const bounds = layout.getBoundingClientRect(); settings.sidebar = width(bounds.right - event.clientX - 6);
    }, () => {});
    handle.title = 'Потяните для изменения ширины. Двойной щелчок — исходный размер.';
    handle.addEventListener('dblclick', () => { delete settings.sidebar; refresh(); save(); });
    handle.addEventListener('keydown', event => {
        if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
        event.preventDefault(); const current = Number.isFinite(settings.sidebar) ? settings.sidebar : 440;
        settings.sidebar = width(event.key === 'Home' ? layout.clientWidth - 320 : event.key === 'End' ? 300 : current + (event.key === 'ArrowLeft' ? 30 : -30)); save();
    });
    panels.forEach((panel, index) => {
        const grip = document.createElement('div'); grip.className = 'panel-height-handle'; grip.tabIndex = 0;
        grip.setAttribute('role', 'separator'); grip.setAttribute('aria-orientation', 'horizontal');
        grip.setAttribute('aria-label', index === 0 ? 'Высота PDF' : 'Высота замечаний');
        grip.setAttribute('aria-valuemin', '280'); grip.setAttribute('aria-valuemax', '6000');
        grip.title = 'Потяните вверх или вниз. Двойной щелчок — исходная высота.';
        panel.append(grip);
        let start;
        grip.addEventListener('pointerdown', event => { start = {y:event.clientY, height:panel.getBoundingClientRect().height}; });
        drag(grip, event => { settings['height'+index] = height(panel, index, start.height + event.clientY - start.y); }, () => {});
        grip.addEventListener('keydown', event => {
            if (!['ArrowUp','ArrowDown','Home','End'].includes(event.key)) return;
            event.preventDefault(); const current = panel.getBoundingClientRect().height;
            settings['height'+index] = height(panel, index, event.key === 'Home' ? 280 : event.key === 'End' ? autoHeight(index) : current + (event.key === 'ArrowUp' ? -30 : 30)); save();
        });
        grip.addEventListener('dblclick', () => { delete settings['height'+index]; refresh(); save(); });
    });
    window.addEventListener('resize', refresh); refresh();
});
