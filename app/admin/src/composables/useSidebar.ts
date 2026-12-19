import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import type { MenuInstance } from 'element-plus';
import { useAuth } from '../store';
import { menuTrail } from '../utils/access';

export function useSidebar() {
  const auth = useAuth();
  const route = useRoute();
  const menu = ref<MenuInstance>();
  const collapsed = ref(false);
  const trail = computed(() => menuTrail(auth.menuTree, route.path));
  const openDirectories = computed(() => trail.value
    .filter(item => item.kind === 'directory')
    .map(item => 'directory:' + item.id));

  watch([openDirectories, collapsed], async () => {
    await nextTick();
    if (!collapsed.value) openDirectories.value.forEach(id => menu.value?.open(id));
  }, { immediate: true });

  const narrow = window.matchMedia('(max-width: 760px)');
  function resize() { collapsed.value = narrow.matches; }
  onMounted(() => {
    resize();
    narrow.addEventListener('change', resize);
  });
  onUnmounted(() => narrow.removeEventListener('change', resize));

  return { menu, collapsed, trail, openDirectories };
}
