<script lang="ts" module>
  import { cli, type PodcastLook } from './api';
  // the pictures come from the CLI (built-in ones and own ones alike), each version once
  const pictures = new Map<string, Promise<string>>();
  export function picture(dir: string, look: PodcastLook): Promise<string> {
    const key = look.cover === 'own' ? `${dir}|${look.version}` : look.cover;
    let found = pictures.get(key);
    if (!found) {
      found = cli<PodcastLook & { image: string }>(['look', dir, '--image']).then((r) => r.image);
      found.catch(() => pictures.delete(key));
      pictures.set(key, found);
    }
    return found;
  }
</script>

<script lang="ts">
  /** The picture or the icon of a podcast; decoration only, the title stands next to it. */
  interface Props { dir: string; look: PodcastLook; show?: 'picture' | 'icon'; size?: number }
  let { dir, look, show = 'picture', size = 64 }: Props = $props();
  let src = $state('');
  const key = $derived(show === 'picture' ? `${dir}|${look.version}` : '');
  $effect(() => {
    if (!key) { src = ''; return; }
    let current = true;
    picture(dir, look).then((s) => { if (current) src = s; }).catch(() => { if (current) src = ''; });
    return () => { current = false; };
  });
</script>

<span class="cover" style:width="{size}px" style:height="{size}px" style:font-size="{size * 0.55}px" aria-hidden="true">
  {#if show === 'picture' && src}<img {src} alt="" />{:else if show === 'icon'}{look.icon}{/if}
</span>

<style>
  .cover { display: inline-flex; align-items: center; justify-content: center; flex: none; border-radius: 16%; overflow: hidden; background: #e8ecf6; line-height: 1; }
  img { width: 100%; height: 100%; object-fit: cover; }
</style>
