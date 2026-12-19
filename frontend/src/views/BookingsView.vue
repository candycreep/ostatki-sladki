<script setup>
import { ref, onMounted } from 'vue'
import { useAuth } from '../stores/auth'
import { bookings, cancel } from '../api/operations'
import { useLoad } from '../state'
import { statuses, dateLabel, timeRange, money } from '../display'
import AsyncBoundary from '../components/AsyncBoundary.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
const auth = useAuth(),
  cursor = ref(null),
  history = ref([]),
  busy = ref(false),
  issue = ref(null),
  notice = ref('')
const { data, pending, error, load } = useLoad(() => bookings(cursor.value))
function change(next) {
  if (next) history.value.push(cursor.value)
  cursor.value = next ? data.value.next_cursor : history.value.pop()
  load()
}
async function reconcile() {
  issue.value = null
  await load()
}
async function remove(id) {
  if (busy.value || !confirm('Отменить бронь и вернуть наборы в продажу?')) return
  busy.value = true
  issue.value = null
  notice.value = ''
  try {
    await cancel(id)
    notice.value = 'Бронь отменена'
    await load()
  } catch (e) {
    issue.value = e
  } finally {
    busy.value = false
  }
}
onMounted(() => {
  if (auth.user?.role === 'buyer') load()
})
</script>
<template>
  <h1>Мои брони</h1>
  <RouterLink v-if="!auth.user" class="pill" to="/login?next=/bookings">Войти</RouterLink>
  <RouterLink v-else-if="auth.staff" to="/bakery">Перейти в кабинет пекарни</RouterLink>
  <RouterLink v-else-if="auth.user.role !== 'buyer'" to="/">Вернуться к наборам</RouterLink>
  <template v-else>
    <p role="status">{{ notice }}</p>
    <ErrorNotice v-if="issue" :error="issue" @retry="reconcile" />
    <AsyncBoundary :pending="pending" :error="error" :empty="!data?.items.length" @retry="load">
      <template #empty
        ><h2>У вас пока нет броней</h2>
        <RouterLink to="/" class="pill">Выбрать набор</RouterLink></template
      >
      <article class="panel booking" v-for="b in data.items" :key="b.id">
        <div>
          <h2>{{ b.offer_title || 'Набор выпечки' }}</h2>
          <p>{{ b.bakery_name }} · {{ b.pickup_address }}</p>
          <p>
            {{ dateLabel(b.pickup_starts_at) }}, {{ timeRange(b) }} · {{ b.bundle_count }} шт.
            <span v-if="b.unit_price_kopecks"
              >· {{ money(b.unit_price_kopecks * b.bundle_count) }}</span
            >
          </p>
          <strong>{{
            Object.hasOwn(statuses, b.status) ? statuses[b.status] : 'Статус уточняется'
          }}</strong>
          <p v-if="b.cancellation_reason">{{ b.cancellation_reason }}</p>
        </div>
        <div v-if="b.status === 'created'">
          <p>Код выдачи</p>
          <b class="code">{{ b.pickup_code }}</b>
          <button
            v-if="Date.now() < Date.parse(b.pickup_starts_at)"
            class="text"
            :disabled="busy"
            @click="remove(b.id)"
          >
            Отменить бронь
          </button>
        </div>
      </article>
      <div class="tools">
        <button v-if="history.length" class="text" @click="change(false)">Назад</button
        ><button v-if="data.next_cursor" class="text" @click="change(true)">Далее</button>
      </div>
    </AsyncBoundary>
  </template>
</template>
