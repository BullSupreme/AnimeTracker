(() => {
    const key = 'animeTracker.favorites';
    const change = 'anime:favorites-changed';

    function normalize(ids) {
        if (!Array.isArray(ids) || !ids.every(id =>
            (typeof id === 'string' || typeof id === 'number') &&
            /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id))
        )) return null;
        return new Set(ids.map(String));
    }

    function readLocal() {
        try {
            return normalize(JSON.parse(localStorage.getItem(key)));
        } catch {
            return null;
        }
    }

    function readCookie() {
        try {
            const entry = document.cookie.split(/;\s*/).find(item => item.startsWith('favorites='));
            return entry ? normalize(JSON.parse(decodeURIComponent(entry.slice('favorites='.length)))) : null;
        } catch {
            return null;
        }
    }

    function save(next) {
        try {
            localStorage.setItem(key, JSON.stringify([...next]));
        } catch {
            return false;
        }
        return true;
    }

    let ids = readLocal();
    if (ids === null) {
        const legacy = readCookie();
        ids = legacy ?? new Set();
        if (legacy && save(ids)) {
            document.cookie = 'favorites=; Max-Age=0; Path=/';
        }
    }

    function commit(next) {
        if (!save(next)) {
            notify('Could not save favorites. Allow site storage or free up space.', true);
            return false;
        }
        ids = next;
        window.dispatchEvent(new Event(change));
        return true;
    }

    function refresh() {
        ids = readLocal() ?? readCookie() ?? new Set();
        window.dispatchEvent(new Event(change));
    }

    window.addEventListener('storage', event => {
        if (event.key === key || event.key === null) refresh();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) refresh();
    });

    window.animeFavorites = {
        has: id => ids.has(String(id)),
        toggle(id) {
            const sid = String(id);
            const next = readLocal() ?? readCookie() ?? new Set(ids);
            if (!next.delete(sid)) next.add(sid);
            commit(next);
        }
    };

    const controls = document.createElement('div');
    controls.className = 'favorites-backup';
    controls.innerHTML = `
        <button type="button" data-save-favorites aria-label="Save favorites" title="Save all favorites as JSON">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>
            <span>Save Favorites</span>
        </button>
        <button type="button" data-import-favorites aria-label="Import favorites" title="Merge favorites from a JSON file">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15V3m-5 5 5-5 5 5M4 16v4h16v-4"/></svg>
            <span>Import</span>
        </button>
        <input type="file" accept=".json,application/json" hidden>`;
    const header = document.querySelector('.header-right, .all-anime-header');
    header.append(controls);
    const status = document.createElement('div');
    status.className = 'favorites-status';
    status.setAttribute('role', 'status');
    status.hidden = true;
    document.body.append(status);
    let timeout;
    function notify(message, error = false) {
        clearTimeout(timeout);
        status.classList.toggle('error', error);
        status.textContent = message;
        status.hidden = false;
        timeout = setTimeout(() => { status.hidden = true; }, error ? 6000 : 3500);
    }

    controls.querySelector('[data-save-favorites]').addEventListener('click', () => {
        // Save the full collection, not just cards in the currently rendered season.
        const favorites = [...(readLocal() ?? ids)];
        const json = JSON.stringify({ version: 1, favorites }, null, 2);
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([json], { type: 'application/json' }));
        link.download = 'AnimeTracker-favorites-' + new Date().toISOString().slice(0, 10) + '.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });

    const fileInput = controls.querySelector('input');
    controls.querySelector('[data-import-favorites]').addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', async () => {
        const file = fileInput.files[0];
        if (!file) return;
        fileInput.value = '';
        let imported;
        try {
            const data = JSON.parse(await file.text());
            if (Array.isArray(data)) imported = normalize(data);
            else if (data?.version === 1) imported = normalize(data.favorites);
        } catch {
            // Unreadable files and invalid JSON must leave the existing list untouched.
        }
        if (!imported) {
            notify('Invalid favorites file. Choose an AnimeTracker JSON backup.', true);
            return;
        }
        const next = new Set(readLocal() ?? ids);
        const before = next.size;
        imported.forEach(id => next.add(id));
        if (commit(next)) notify(`Added ${next.size - before} · ${next.size} favorites total`);
    });
})();
