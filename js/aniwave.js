// Update this address if AniWave moves. Both pages use it without a rebuild.
const ANIWAVE_HOME = 'https://aniwave.ms/home';

function aniWaveUrl({ english_title, name }) {
    const title = english_title?.trim() || name?.trim();
    if (!title) return ANIWAVE_HOME;

    const url = new URL('/search', ANIWAVE_HOME);
    url.searchParams.set('keyword', title);
    return url.href;
}
