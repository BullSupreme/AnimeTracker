const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const { chromium } = require('playwright');

(async () => {
    const root = path.resolve(__dirname, '..');
    const server = http.createServer((request, response) => {
        const file = path.resolve(root, '.' + decodeURIComponent(request.url.split('?')[0]));
        if (!file.startsWith(root + path.sep)) { response.writeHead(403).end(); return; }
        try {
            const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.svg': 'image/svg+xml' };
            response.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
            response.end(fs.readFileSync(file));
        } catch { response.writeHead(404).end(); }
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    let browser;
    try {
        browser = await chromium.launch({ headless: true, executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined });
        const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.stack));
        await context.route('https://**', route => route.fulfill({ contentType: 'text/html', body: 'Search' }));
        async function checkClick(link) {
            const expected = await link.getAttribute('href');
            const [tab] = await Promise.all([
                context.waitForEvent('page', { timeout: 5000 }),
                link.click()
            ]);
            assert.equal(tab.url(), expected);
            assert.equal(context.pages().length, 2);
            await tab.close();
        }
        await page.route('https://**', route => process.env.RECENT_DAYS_SCREENSHOTS ? route.continue() : route.abort());
        await page.goto(`http://127.0.0.1:${server.address().port}/index.html`, { waitUntil: 'domcontentloaded' });
        const invalidLinks = await page.locator('.anime-card[data-anime-id]').evaluateAll(cards =>
            cards.filter(card => {
                const title = card.querySelector('.anime-english-title')?.textContent.trim()
                    || card.querySelector('.anime-title').textContent.trim();
                const link = card.querySelector('.aniwave-btn');
                const slug = window.aniWaveLinks[card.dataset.animeId];
                if (slug) return link?.pathname !== '/watch/' + slug;
                return link?.textContent !== 'AniWave' || link.pathname !== '/search'
                    || new URL(link.href).searchParams.get('keyword') !== title;
            }).map(card => card.dataset.animeId)
        );
        assert.deepEqual(invalidLinks, []);
        const [direct, slug] = await page.evaluate(() => {
            const [id, path] = Object.entries(window.aniWaveLinks)[0];
            return [aniWaveUrl({ id, name: 'Title', english_title: 'English' }), path];
        });
        assert.equal(new URL(direct).pathname, '/watch/' + slug);
        const originalLink = await page.locator('#list-view .aniwave-btn').first().getAttribute('href');
        await checkClick(page.locator('#list-view .aniwave-btn:visible').first());
        const logo = page.getByRole('heading', { name: 'AnimeTracker', exact: true }).locator('img');
        assert(await logo.evaluate(img => img.complete && img.naturalWidth > 0));
        const favicon = 'assets/brand/anime-tracker-favicon.png';
        assert.equal(await page.locator('link[rel="icon"]').getAttribute('href'), favicon);
        const iconResponse = await page.request.get(`http://127.0.0.1:${server.address().port}/${favicon}`);
        assert(iconResponse.ok());
        assert.equal(iconResponse.headers()['content-type'], 'image/png');
        const catalogResponse = await page.request.get(`http://127.0.0.1:${server.address().port}/all-anime.html`);
        assert((await catalogResponse.text()).includes(`href="${favicon}"`));
        if (process.env.BRAND_PREVIEW_PATH) {
            await page.locator('header').screenshot({ path: process.env.BRAND_PREVIEW_PATH });
            console.log(process.env.BRAND_PREVIEW_PATH);
        }
        if (process.env.BRAND_EXPORT_PATH) {
            const assetPage = await browser.newPage({ viewport: { width: 540, height: 104 }, deviceScaleFactor: 2 });
            await assetPage.goto(`http://127.0.0.1:${server.address().port}/assets/brand/anime-tracker-logo.svg`);
            await assetPage.screenshot({ path: process.env.BRAND_EXPORT_PATH, omitBackground: true });
            await assetPage.close();
        }
        const rail = page.locator('#recent-days-rail');
        const popup = page.locator('#recent-day-popup');
        const backdrop = page.locator('.recent-day-backdrop');
        assert(await backdrop.isHidden());
        assert(await rail.isVisible());
        assert.equal(await rail.locator('[data-recent-day]').count(), 7);
        const dates = await rail.locator('[data-recent-day]').evaluateAll(buttons => buttons.map(b => b.dataset.recentDay));
        for (let i = 1; i < dates.length; i++) assert.equal((Date.parse(dates[i - 1]) - Date.parse(dates[i])) / 864e5, 1);
        const before = await page.locator('main').boundingBox();
        await rail.locator('button').first().click();
        assert.match(await backdrop.evaluate(el => getComputedStyle(el).backdropFilter), /blur\([1-9]/);
        await popup.locator('h2').click();
        assert(await popup.isVisible());
        await backdrop.click({ position: { x: 10, y: 10 } });
        assert(await popup.isHidden());
        assert(await backdrop.isHidden());
        assert.equal(await rail.locator('[aria-expanded="true"]').count(), 0);
        assert(await rail.locator('button').first().evaluate(el => el === document.activeElement));
        await rail.locator('button').nth(1).click();
        assert(await popup.isVisible());
        assert(await rail.isVisible());
        assert.deepEqual(await page.locator('main').boundingBox(), before);
        const visiblePanel = popup.locator('[data-recent-lineup]:visible');
        assert.equal(await visiblePanel.getAttribute('data-recent-lineup'), dates[1]);
        assert(await visiblePanel.locator('.anime-card').count() > 0);
        await checkClick(visiblePanel.locator('.aniwave-btn').first());
        if (process.env.RECENT_DAYS_SCREENSHOTS) {
            await page.waitForFunction(() => [...document.querySelectorAll('[data-recent-lineup]:not([hidden]) .anime-poster')].slice(0, 3).every(img => img.complete && img.naturalWidth > 0), null, { timeout: 10000 }).catch(() => {});
            await visiblePanel.locator('.anime-grid').evaluate(el => Promise.all(el.getAnimations().map(animation => animation.finished)));
            const screenshot = path.join(process.env.RECENT_DAYS_SCREENSHOTS, 'recent-days-desktop.png');
            await page.screenshot({ path: screenshot });
            console.log(screenshot);
        }
        const first = visiblePanel.locator('.anime-card').first();
        const id = await first.getAttribute('data-anime-id');
        await first.locator('.favorite-btn').click();
        assert(await first.evaluate(card => card.classList.contains('favorite')));
        assert(await page.evaluate(id => JSON.parse(localStorage.getItem('animeTracker.favorites')).includes(id), id));
        assert((await first.locator('.main-link-btn').getAttribute('href')).includes('anilist.co'));
        const allCount = await visiblePanel.locator('.anime-card').count();
        // The popup covers the controls visually; invoke the actual filter button handler.
        await page.locator('.list-tab[data-list-tab="favorites"]').evaluate(button => button.click());
        assert.equal(await visiblePanel.locator('.anime-card:visible').count(), 1);
        assert.equal(await visiblePanel.locator('.anime-card:visible').getAttribute('data-anime-id'), id);
        await rail.locator('button').nth(1).click();
        assert.equal(await visiblePanel.locator('.anime-card:visible').count(), 1);
        await first.locator('.favorite-btn').click();
        assert.equal(await visiblePanel.locator('.anime-card:visible').count(), 0);
        assert.equal(await visiblePanel.locator('.recent-day-no-data:visible').textContent(), 'No favorite anime aired on this day.');
        await page.locator('.list-tab[data-list-tab="all"]').evaluate(button => button.click());
        assert.equal(await visiblePanel.locator('.anime-card:visible').count(), allCount);
        await first.locator('.favorite-btn').click();
        await page.selectOption('#layout-selector', 'table');
        assert.equal(await page.locator('#list-view .table-cell-streaming .aniwave-btn').first().getAttribute('href'), originalLink);
        for (const width of [1920, 1280, 900]) {
            await page.setViewportSize({ width, height: 1080 });
            const rows = page.locator('#list-view .anime-card:visible');
            const columns = await rows.evaluateAll(cards => cards.map(card => ({
                columns: getComputedStyle(card).gridTemplateColumns,
                titleWidth: card.querySelector('.table-cell-title').getBoundingClientRect().width,
                height: card.getBoundingClientRect().height
            })));
            assert(columns.length > 1);
            assert(columns.every(row => row.titleWidth > 200), `Narrow title column at ${width}px: ${JSON.stringify(columns.find(row => row.titleWidth <= 200))}`);
            const aligned = await page.locator('#list-view .anime-grid:visible').evaluateAll(grids => grids.every(grid => {
                const cards = [...grid.querySelectorAll('.anime-card')].filter(card => card.getBoundingClientRect().width);
                const header = cards.find(card => card.classList.contains('table-header'));
                if (!header) return true;
                const expected = header.querySelector('.table-cell-title').getBoundingClientRect();
                return cards.every(card => {
                    const title = card.querySelector('.table-cell-title').getBoundingClientRect();
                    return Math.abs(title.x - expected.x) < 2 && Math.abs(title.width - expected.width) < 2;
                });
            }));
            assert(aligned, `Misaligned columns at ${width}px`);
            assert(columns.every(row => row.height < 250), `Excessive title wrapping at ${width}px`);
        }
        await page.setViewportSize({ width: 1920, height: 1080 });
        assert.equal(await popup.locator('.table-cell-title').count(), 0);
        await rail.locator('button').nth(2).click();
        assert.equal(await popup.locator('[data-recent-lineup]:visible').getAttribute('data-recent-lineup'), dates[2]);
        await page.keyboard.press('Escape');
        assert(await backdrop.isHidden());
        assert(!(await popup.isVisible()));
        assert(await rail.isVisible());
        await checkClick(page.locator('#list-view .table-cell-streaming .aniwave-btn:visible').first());
        if (process.env.TABLE_PREVIEW_PATH) {
            await page.screenshot({ path: process.env.TABLE_PREVIEW_PATH });
        }
        await page.setViewportSize({ width: 390, height: 844 });
        await page.reload();
        await page.selectOption('#layout-selector', 'grid');
        const mobileWidth = await page.evaluate(() => document.documentElement.scrollWidth);
        assert(!(await rail.isVisible()));
        await page.locator('#recent-days-toggle').click();
        await rail.locator('button').nth(1).click();
        assert(await rail.isVisible());
        const railBox = await rail.boundingBox();
        const popupBox = await popup.boundingBox();
        const headerBox = await page.locator('header').boundingBox();
        assert(popupBox.y >= headerBox.y + headerBox.height);
        assert(popupBox.x >= railBox.x + railBox.width);
        assert(popupBox.x + popupBox.width <= 390);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), mobileWidth);
        const logoBounds = await logo.boundingBox();
        const countBounds = await page.locator('.header-right').boundingBox();
        assert(logoBounds.x + logoBounds.width <= countBounds.x);
        const savedFavorite = popup.locator('[data-recent-lineup]:visible .anime-card').first();
        assert(await savedFavorite.evaluate(card => card.classList.contains('favorite')));
        await savedFavorite.locator('.favorite-btn').click();
        assert(await page.locator(`.anime-card[data-anime-id="${id}"]`).evaluateAll(cards => cards.every(card => !card.classList.contains('favorite'))));
        if (process.env.RECENT_DAYS_SCREENSHOTS) {
            const screenshot = path.join(process.env.RECENT_DAYS_SCREENSHOTS, 'recent-days-mobile.png');
            await page.screenshot({ path: screenshot });
            console.log(screenshot);
        }
        assert.deepEqual(errors, []);
        await page.mouse.click(12, 12);
        assert(await popup.isHidden());
        assert(await backdrop.isHidden());
        assert(await rail.isVisible());
        await rail.locator('button').first().click();
        await popup.locator('.recent-day-close').click();
        assert(await backdrop.isHidden());
        // An explicit choice survives refresh and overrides the viewport default.
        await page.reload();
        assert(await rail.isVisible());
        assert.equal(await page.locator('#recent-days-toggle').getAttribute('aria-expanded'), 'true');
        assert(!(await popup.isVisible()));
        await page.locator('#recent-days-toggle').click();
        await page.reload();
        assert(!(await rail.isVisible()));
        assert.equal(await page.locator('#recent-days-toggle').getAttribute('aria-expanded'), 'false');
        await page.setViewportSize({ width: 1920, height: 1080 });
        await page.reload();
        assert(!(await rail.isVisible()));
        await page.locator('#recent-days-toggle').click();
        await page.reload();
        assert(await rail.isVisible());
        for (const width of [1536, 1280, 1024, 768, 390]) {
            await page.setViewportSize({ width, height: 900 });
            const mainBox = await page.locator('main').boundingBox();
            const sideBox = await rail.boundingBox();
            assert(mainBox.x >= sideBox.x + sideBox.width, `Rail overlaps main at ${width}px`);
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `Overflow at ${width}px`);
        }
        await page.locator('#recent-days-toggle').click();
        const toggleBox = await page.locator('#recent-days-toggle').boundingBox();
        const controlsBox = await page.locator('.section-title-controls').first().boundingBox();
        assert(controlsBox.y >= toggleBox.y + toggleBox.height);

        // Simulate an upgrade from the 30-day cookie, then its expiry.
        const cards = page.locator('#list-view .anime-card[data-anime-id]');
        const legacyID = await cards.first().getAttribute('data-anime-id');
        await page.evaluate(id => {
            localStorage.removeItem('animeTracker.favorites');
            document.cookie = 'favorites=' + encodeURIComponent(JSON.stringify([Number(id), id])) + '; path=/';
        }, legacyID);
        await page.reload();
        assert(await cards.first().evaluate(card => card.classList.contains('favorite')));
        await page.context().clearCookies({ name: 'favorites' });
        await page.reload();
        assert(await cards.first().evaluate(card => card.classList.contains('favorite')));
        const catalog = await context.newPage();
        catalog.on('pageerror', error => errors.push(error.stack));
        await catalog.route('https://**/*', route => route.abort());
        await catalog.goto(new URL('all-anime.html', page.url()).href, { waitUntil: 'domcontentloaded' });
        assert(await catalog.evaluate(id => window.catalogDiscovery.isFavorite(id), legacyID));
        await catalog.evaluate(id => window.catalogDiscovery.toggleFavorite(id), legacyID);
        await page.waitForFunction(() => !document.querySelector('#list-view .anime-card').classList.contains('favorite'));
        await page.evaluate(id => {
            document.cookie = 'favorites=' + encodeURIComponent(JSON.stringify([id])) + '; path=/';
        }, legacyID);
        await page.reload();
        assert(!(await cards.first().evaluate(card => card.classList.contains('favorite'))));
        await cards.first().locator('.favorite-btn').evaluate(button => button.click());
        await catalog.waitForFunction(id => window.catalogDiscovery.isFavorite(id), legacyID);
        const upcoming = page.locator('#list-view .upcoming-card').first();
        const upcomingID = await upcoming.getAttribute('data-anime-id');
        const importFile = async (tab, buffer) => {
            const picker = tab.waitForEvent('filechooser');
            await tab.getByRole('button', { name: 'Import favorites' }).click();
            await (await picker).setFiles({ name: 'favorites.json', mimeType: 'application/json', buffer });
        };
        const downloadBackup = async tab => {
            const pending = tab.waitForEvent('download');
            await tab.getByRole('button', { name: 'Save favorites' }).click();
            const download = await pending;
            assert.match(download.suggestedFilename(), /\.json$/);
            return fs.readFileSync(await download.path());
        };
        const extra = Array.from({ length: 1000 }, (_, i) => String(900000 + i));
        await importFile(page, Buffer.from(JSON.stringify([...extra, upcomingID, Number(upcomingID)])));
        await page.locator('.favorites-status').filter({ hasText: '1002 favorites total' }).waitFor();
        assert(await upcoming.evaluate(card => card.classList.contains('favorite')));
        const backup = await downloadBackup(page);
        const expected = [legacyID, ...extra, upcomingID];
        assert.deepEqual(JSON.parse(backup).favorites, expected);
        await page.evaluate(() => localStorage.removeItem('animeTracker.favorites'));
        await page.context().clearCookies({ name: 'favorites' });
        await catalog.reload({ waitUntil: 'domcontentloaded' });
        assert(!(await catalog.evaluate(id => window.catalogDiscovery.isFavorite(id), legacyID)));
        await importFile(catalog, backup);
        await catalog.locator('.favorites-status').filter({ hasText: '1002 favorites total' }).waitFor();
        await page.waitForFunction(() => document.querySelector('#list-view .upcoming-card').classList.contains('favorite'));
        await importFile(catalog, Buffer.from('{"version":1,"favorites":[123,null]}'));
        await catalog.locator('.favorites-status.error').waitFor();
        assert.deepEqual(JSON.parse(await downloadBackup(catalog)).favorites, expected);
        await page.reload();
        assert(await upcoming.evaluate(card => card.classList.contains('favorite')));
        await catalog.close();
        assert.deepEqual(errors, []);
        console.log('Browser checks passed: seven days, wide-screen layout, day switching, favorites-only popups, empty state, live filtering, links, table isolation, Escape, mobile, saved visibility, and zoom-width overlap checks');
    } finally {
        await browser?.close();
        server.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
