document.addEventListener('DOMContentLoaded', () => {
    const rail = document.getElementById('recent-days-rail');
    const toggle = document.getElementById('recent-days-toggle');
    const popup = document.getElementById('recent-day-popup');
    if (!rail || !toggle || !popup) return;
    const buttons = [...rail.querySelectorAll('[data-recent-day]')];
    const panels = [...popup.querySelectorAll('[data-recent-lineup]')];
    const title = popup.querySelector('h2');
    const close = popup.querySelector('.recent-day-close');
    const backdrop = document.createElement('div');
    backdrop.className = 'recent-day-backdrop';
    backdrop.hidden = true;
    popup.before(backdrop);
    let selected = null;
    function syncFavoritesFilter() {
        const favoritesOnly = document.querySelector('.list-tab.active')?.dataset.listTab === 'favorites';
        panels.forEach(panel => {
            const cards = [...panel.querySelectorAll('.anime-card')];
            cards.forEach(card => {
                const hidden = favoritesOnly && !card.classList.contains('favorite');
                if (hidden) card.querySelector('.trailer-close-btn')?.click();
                card.hidden = hidden;
            });
            let empty = panel.querySelector('.recent-day-no-data');
            if (!empty) {
                empty = document.createElement('p');
                empty.className = 'recent-day-no-data';
                panel.appendChild(empty);
            }
            empty.textContent = favoritesOnly ? 'No favorite anime aired on this day.' : 'No releases saved for this day.';
            empty.hidden = cards.some(card => !card.hidden);
        });
    }
    document.addEventListener('anime:list-filter-updated', syncFavoritesFilter);
    syncFavoritesFilter();
    const header = document.querySelector('header');
    if (header) {
        const positionBelowHeader = () => {
            const top = Math.max(78, Math.ceil(header.getBoundingClientRect().height) + 12);
            document.documentElement.style.setProperty('--recent-days-top', `${top}px`);
        };
        positionBelowHeader();
        new ResizeObserver(positionBelowHeader).observe(header);
    }

    function closePopup() {
        popup.hidden = true;
        backdrop.hidden = true;
        popup.querySelectorAll('.trailer-close-btn').forEach(button => button.click());
        buttons.forEach(button => button.setAttribute('aria-expanded', 'false'));
        selected?.focus();
    }

    function setRail(open) {
        rail.hidden = !open;
        document.body.classList.toggle('recent-days-open', open);
        toggle.setAttribute('aria-expanded', String(open));
        if (!open && !popup.hidden) closePopup();
    }

    const visibilityKey = 'recentDaysRailOpen';
    let savedVisibility = null;
    try {
        savedVisibility = localStorage.getItem(visibilityKey);
    } catch {
        // The panel still works when browser storage is unavailable.
    }
    setRail(savedVisibility === 'true' ||
        (savedVisibility !== 'false' && window.matchMedia('(min-width: 1760px)').matches));
    toggle.addEventListener('click', () => {
        const open = rail.hidden;
        setRail(open);
        try {
            localStorage.setItem(visibilityKey, String(open));
        } catch {
            // Keep the current choice usable even if it cannot be saved.
        }
    });
    buttons.forEach(button => button.addEventListener('click', () => {
        popup.querySelectorAll('.trailer-close-btn').forEach(control => control.click());
        selected = button;
        syncFavoritesFilter();
        panels.forEach(panel => { panel.hidden = panel.dataset.recentLineup !== button.dataset.recentDay; });
        buttons.forEach(day => day.setAttribute('aria-expanded', String(day === button)));
        title.textContent = button.dataset.dayTitle;
        backdrop.hidden = false;
        popup.hidden = false;
        popup.scrollTop = 0;
        close.focus({ preventScroll: true });
    }));
    close.addEventListener('click', closePopup);
    backdrop.addEventListener('click', closePopup);
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !popup.hidden && !document.querySelector('#anime-modal.active')) {
            closePopup();
        }
    });
});
