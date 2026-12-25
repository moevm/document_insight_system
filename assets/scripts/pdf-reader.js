export class ContinuousPdfReader {
    constructor(container, pdf, options) {
        this.container = container;
        this.pdf = pdf;
        this.options = options;
        this.entries = new Map();
        this.queue = Promise.resolve();
        this.generation = 0;
        this.currentPage = 1;
        this.navigation = 0;
        this.scrollFrame = null;
        this.scroll = container.parentElement;
        this.scroll.addEventListener('scroll', () => {
            if (this.scrollFrame) return;
            this.scrollFrame = requestAnimationFrame(() => {
                this.scrollFrame = null;
                this.trackPage();
            });
        }, {passive: true});
    }

    stage(number) { return this.entries.get(number)?.stage; }
    layer(number) { return this.entries.get(number)?.layer; }
    ready(number) { return Boolean(this.entries.get(number)?.ready); }

    async mount() {
        if (!this.pdf.numPages) throw new Error('В PDF нет страниц.');
        this.firstViewport = (await this.pdf.getPage(1)).getViewport({scale: 1});
        await this.resize();
    }

    dimensions(viewport) {
        const setting = this.options.zoom();
        const scale = setting === 'fit' ? Math.max(0.1, (this.scroll.clientWidth - 40) / viewport.width) : Number(setting);
        return {width: viewport.width * scale, height: viewport.height * scale, scale};
    }

    async resize() {
        const target = this.target;
        const preserveTarget = target && Date.now() < this.pinUntil;
        const anchor = this.currentPage;
        const oldStage = this.stage(anchor);
        const fraction = oldStage ? (this.scroll.scrollTop - oldStage.offsetTop) / oldStage.clientHeight : 0;
        const previous = this.entries;
        const generation = ++this.generation;
        this.observer?.disconnect();
        for (const entry of previous.values()) entry.task?.cancel();
        this.entries = new Map();
        this.container.replaceChildren();
        for (let number = 1; number <= this.pdf.numPages; number++) {
            const viewport = previous.get(number)?.viewport || this.firstViewport;
            const size = this.dimensions(viewport);
            const stage = document.createElement('div');
            stage.className = 'pdf-page';
            stage.dataset.page = number;
            stage.setAttribute('role', 'group');
            stage.setAttribute('aria-label', `Страница ${number}`);
            Object.assign(stage.style, {width: `${size.width}px`, height: `${size.height}px`});
            const canvas = document.createElement('canvas');
            canvas.className = 'pdf-page-canvas';
            canvas.setAttribute('aria-label', `Содержимое страницы ${number}`);
            const layer = document.createElement('div');
            layer.className = 'pdf-page-annotations';
            layer.setAttribute('aria-label', `Отметки на странице ${number}`);
            const placeholder = document.createElement('p');
            placeholder.className = 'pdf-page-placeholder';
            placeholder.textContent = 'Загрузка страницы…';
            stage.append(canvas, layer, placeholder);
            this.entries.set(number, {stage, canvas, layer, placeholder, viewport, ready: false, pending: null});
            this.container.append(stage);
        }
        this.scroll.scrollTop = this.stage(anchor).offsetTop + fraction * this.stage(anchor).clientHeight;
        await this.ensure(anchor);
        if (generation !== this.generation) return;
        this.scroll.scrollTop = this.stage(anchor).offsetTop + fraction * this.stage(anchor).clientHeight;
        this.observer = new IntersectionObserver(entries => {
            for (const item of entries) {
                const number = Number(item.target.dataset.page);
                const entry = this.entries.get(number);
                if (entry) entry.near = item.isIntersecting;
                if (item.isIntersecting) this.ensure(number);
            }
        }, {root: this.scroll, rootMargin: '600px 0px'});
        for (const entry of this.entries.values()) this.observer.observe(entry.stage);
        // A fit-width resize can interrupt a pending jump while canvases are loading.
        if (this.target && (preserveTarget || this.target !== target)) {
            await this.goTo(this.target.number, this.target.rect);
        } else this.trackPage();
    }

    ensure(number) {
        const entry = this.entries.get(number);
        if (!entry || entry.ready) return Promise.resolve(entry);
        if (entry.pending) return entry.pending;
        const generation = this.generation;
        entry.pending = this.queue.catch(() => {}).then(async () => {
            if (generation !== this.generation) return null;
            if (!entry.near && number !== this.currentPage && number !== this.destination) return null;
            const page = await this.pdf.getPage(number);
            if (generation !== this.generation) return null;
            entry.viewport = page.getViewport({scale: 1});
            const size = this.dimensions(entry.viewport);
            Object.assign(entry.stage.style, {width: `${size.width}px`, height: `${size.height}px`});
            const ratio = Math.min(window.devicePixelRatio || 1, 2);
            entry.canvas.width = Math.floor(size.width * ratio);
            entry.canvas.height = Math.floor(size.height * ratio);
            entry.canvas.style.width = `${size.width}px`;
            entry.canvas.style.height = `${size.height}px`;
            entry.task = page.render({canvasContext: entry.canvas.getContext('2d'), viewport: page.getViewport({scale: size.scale}),
                transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : null});
            await entry.task.promise;
            if (generation !== this.generation) return null;
            entry.task = null;
            entry.ready = true;
            entry.placeholder.hidden = true;
            this.options.onRender();
            return entry;
        }).catch(error => {
            if (generation === this.generation && error.name !== 'RenderingCancelledException') {
                entry.placeholder.textContent = 'Не удалось загрузить страницу. Нажмите, чтобы повторить.';
                entry.placeholder.onclick = () => { entry.pending = null; this.ensure(number); };
                this.options.onError(error);
            }
            return null;
        }).finally(() => { entry.pending = null; });
        this.queue = entry.pending;
        return entry.pending;
    }

    async goTo(value, rect) {
        const number = Math.max(1, Math.min(this.pdf.numPages, Math.trunc(Number(value) || 1)));
        const navigation = ++this.navigation;
        this.destination = number;
        this.target = {number, rect};
        this.pinUntil = Date.now() + 1800;
        const generation = this.generation;
        const entry = await this.ensure(number);
        if (!entry || generation !== this.generation || navigation !== this.navigation) return;
        this.setPage(number);
        this.scroll.scrollTo({top: Math.max(0, entry.stage.offsetTop + (rect ? rect[1] * entry.stage.clientHeight - 60 : -12)),
            left: rect ? Math.max(0, entry.stage.offsetLeft + rect[0] * entry.stage.clientWidth - this.scroll.clientWidth / 4) : 0,
            behavior: 'smooth'});
        this.options.onRender();
    }

    setPage(number) {
        if (number === this.currentPage) return;
        this.currentPage = number;
        this.options.onPageChange(number);
    }

    trackPage() {
        const focus = this.scroll.scrollTop + Math.min(150, this.scroll.clientHeight / 3);
        let active = 1;
        for (const [number, entry] of this.entries) {
            if (entry.stage.offsetTop > focus) break;
            active = number;
        }
        this.setPage(active);
        this.ensure(active);
        let released = false;
        for (const [number, entry] of this.entries) {
            if (entry.ready && Math.abs(number - active) > 4 && !(number === this.destination && Date.now() < this.pinUntil)) {
                entry.canvas.width = 0;
                entry.canvas.height = 0;
                entry.ready = false;
                entry.layer.replaceChildren();
                entry.placeholder.hidden = false;
                released = true;
            }
        }
        if (released) this.options.onRender();
    }
}
