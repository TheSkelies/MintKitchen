/**
 * Разбор ссылок на видео-рецепты.
 *
 * Поддерживаемые источники:
 *   - YouTube: watch?v=, youtu.be/, shorts/, live/, embed/
 *   - RuTube:  rutube.ru/video/<id>/, rutube.ru/play/embed/<id>/
 *   - VK:      vk.com/video-123_456, vkvideo.ru/video-123_456, vk.com/video_ext.php?oid&id&hash
 *   - Прямые файлы: .mp4 / .webm / .ogg / .ogv / .mov / .m4v
 *   - Остальное → external (открываем в новой вкладке)
 */

export type VideoProvider = 'youtube' | 'rutube' | 'vk' | 'file' | 'other';
export type VideoSourceKind = 'iframe' | 'video' | 'external';

export interface VideoSource {
  kind: VideoSourceKind;
  url: string;
  provider: VideoProvider;
  thumbnail?: string;
}

const YOUTUBE_ID = /^[A-Za-z0-9_-]{11}$/;
const DIRECT_FILE = /\.(mp4|webm|ogg|ogv|mov|m4v)$/i;

const normalizeHost = (hostname: string): string =>
  hostname.replace(/^www\./, '').toLowerCase();

const hostMatches = (hostname: string, domain: string): boolean =>
  hostname === domain || hostname.endsWith(`.${domain}`);

const youtubeIdFromUrl = (url: URL): string | null => {
  const host = normalizeHost(url.hostname);

  if (host === 'youtu.be') {
    const id = url.pathname.split('/').filter(Boolean)[0];
    return id && YOUTUBE_ID.test(id) ? id : null;
  }

  if (!hostMatches(host, 'youtube.com')) return null;

  const queryId = url.searchParams.get('v');
  if (queryId && YOUTUBE_ID.test(queryId)) return queryId;

  const match = url.pathname.match(/\/(?:embed|shorts|live)\/([A-Za-z0-9_-]{11})/);
  return match ? match[1] : null;
};

const rutubeIdFromUrl = (url: URL): string | null => {
  const host = normalizeHost(url.hostname);
  if (!hostMatches(host, 'rutube.ru')) return null;

  const match = url.pathname.match(/\/(?:video|play\/embed)\/([0-9a-fA-F]{32})/);
  return match ? match[1] : null;
};

interface VkEmbedParts {
  oid: string;
  id: string;
  hash?: string;
}

const vkEmbedFromUrl = (url: URL): VkEmbedParts | null => {
  const host = normalizeHost(url.hostname);
  const isVkHost =
    hostMatches(host, 'vk.com') ||
    hostMatches(host, 'vk.ru') ||
    hostMatches(host, 'vkvideo.ru');

  if (!isVkHost) return null;

  if (url.pathname.includes('video_ext.php')) {
    const oid = url.searchParams.get('oid');
    const id = url.searchParams.get('id');
    if (!oid || !id) return null;
    return { oid, id, hash: url.searchParams.get('hash') || undefined };
  }

  const match = url.pathname.match(/\/video(-?\d+)_(\d+)/);
  if (!match) return null;

  return { oid: match[1], id: match[2] };
};

export function resolveVideoSource(rawUrl: string): VideoSource {
  const trimmed = (rawUrl ?? '').trim();
  if (!trimmed) return { kind: 'external', url: '', provider: 'other' };

  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    return { kind: 'external', url: trimmed, provider: 'other' };
  }

  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    return { kind: 'external', url: trimmed, provider: 'other' };
  }

  const youtubeId = youtubeIdFromUrl(url);
  if (youtubeId) {
    return {
      kind: 'iframe',
      provider: 'youtube',
      url: `https://www.youtube.com/embed/${youtubeId}?autoplay=1&rel=0`,
      thumbnail: `https://i.ytimg.com/vi/${youtubeId}/hqdefault.jpg`,
    };
  }

  const rutubeId = rutubeIdFromUrl(url);
  if (rutubeId) {
    const embed = new URL(`https://rutube.ru/play/embed/${rutubeId}`);
    // Приватные ссылки RuTube содержат параметр p — сохраняем его.
    const privateKey = url.searchParams.get('p');
    if (privateKey) embed.searchParams.set('p', privateKey);

    return {
      kind: 'iframe',
      provider: 'rutube',
      url: embed.toString(),
      thumbnail: `https://rutube.ru/api/video/${rutubeId}/thumbnail/?redirect=1`,
    };
  }

  const vk = vkEmbedFromUrl(url);
  if (vk) {
    const params = new URLSearchParams({ oid: vk.oid, id: vk.id });
    if (vk.hash) params.set('hash', vk.hash);
    params.set('hd', '2');

    return {
      kind: 'iframe',
      provider: 'vk',
      url: `https://vk.com/video_ext.php?${params.toString()}`,
    };
  }

  if (DIRECT_FILE.test(url.pathname)) {
    return { kind: 'video', provider: 'file', url: trimmed };
  }

  return { kind: 'external', url: trimmed, provider: 'other' };
}
