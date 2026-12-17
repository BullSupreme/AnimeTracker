// Update this address if AniWave moves. Both pages use it without a rebuild.
const ANIWAVE_HOME = 'https://aniwave.ms/home';

function aniWaveUrl({ id, english_title, name }) {
    const slug = window.aniWaveLinks?.[id];
    if (slug && /^[a-z0-9-]+-\d+$/.test(slug)) {
        return new URL('/watch/' + slug, ANIWAVE_HOME).href;
    }

    const title = english_title?.trim() || name?.trim();
    if (!title) return ANIWAVE_HOME;

    const url = new URL('/search', ANIWAVE_HOME);
    url.searchParams.set('keyword', title);
    return url.href;
}
