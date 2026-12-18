<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Croissant,
  LogOut,
  UserRound,
  ShoppingBag,
  Store,
  MapPin,
  ChevronDown,
} from 'lucide-vue-next'
import { useAuth } from './stores/auth'
import ErrorNotice from './components/ErrorNotice.vue'
import LocationPicker from './components/LocationPicker.vue'
import { useLocation } from './stores/location'
const auth = useAuth(),
  place = useLocation(),
  router = useRouter(),
  route = useRoute()
const picker = ref(null),
  notice = ref('')
onMounted(auth.restore)
async function exit() {
  notice.value = ''
  try {
    await auth.logout()
  } catch {
    notice.value = 'Вы вышли на этом устройстве. Сервер не подтвердил завершение сеанса.'
  }
  await router.push('/')
}
</script>
<template>
  <a class="skip" href="#content">К содержанию</a>
  <header>
    <div class="wrap bar">
      <RouterLink class="brand" to="/" aria-label="Остатки сладки, главная"
        ><Croissant aria-hidden="true" :size="34" stroke-width="2.3" />Остатки сладки</RouterLink
      >
      <button class="location" @click="picker.open()">
        <MapPin aria-hidden="true" :size="18" /><span>{{ place.point.address }}</span
        ><ChevronDown aria-hidden="true" :size="16" />
      </button>
      <nav aria-label="Основное меню">
        <RouterLink v-if="auth.staff" to="/bakery"
          ><Store aria-hidden="true" :size="19" />Пекарня</RouterLink
        >
        <RouterLink v-else :to="auth.user ? '/bookings' : '/login?next=/bookings'"
          ><ShoppingBag aria-hidden="true" :size="19" />Мои брони</RouterLink
        >
        <button v-if="auth.user" class="pill" @click="exit" :title="auth.user.email">
          <LogOut aria-hidden="true" :size="18" />Выйти
        </button>
        <RouterLink
          v-else
          class="pill"
          :to="{
            path: '/login',
            query: route.path === '/login' ? route.query : { next: route.fullPath },
          }"
          ><UserRound aria-hidden="true" :size="18" />Войти</RouterLink
        >
      </nav>
    </div>
  </header>
  <LocationPicker ref="picker" />
  <main id="content" class="wrap" tabindex="-1">
    <p v-if="notice" role="status">{{ notice }}</p>
    <ErrorNotice v-if="auth.problem" :error="auth.problem" @retry="auth.restore" />
    <RouterView v-if="auth.ready" :key="route.path + (auth.user?.id || 'guest')" />
    <p v-else role="status">Открываем витрину…</p>
  </main>
  <footer class="wrap">Остатки сладки <span>Омск · Самовывоз из пекарни</span></footer>
</template>
