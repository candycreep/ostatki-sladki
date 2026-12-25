<script setup>
import { ref, onMounted, computed, onUnmounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, Clock3, MapPin, Minus, Plus, CheckCircle } from 'lucide-vue-next'
import { useAuth } from '../stores/auth'
import { useLoad, useSubmit } from '../state'
import { offer, reserve } from '../api/operations'
import { money, photo, dateLabel, timeRange } from '../display'
import ErrorNotice from '../components/ErrorNotice.vue'
import AsyncBoundary from '../components/AsyncBoundary.vue'
const route = useRoute(),
  auth = useAuth()
const { data: item, pending, error, load } = useLoad(() => offer(route.params.id))
const confirmation = ref(null)
const count = ref(1),
  booked = ref(null),
  now = ref(Date.now())
const { busy, error: problem, submit } = useSubmit((body, key) => reserve(body.id, body.count, key))
const limit = computed(() => Math.min(3, item.value.remaining))
// An answer without booking_closes_at comes from an API older than contract 1.2.0
const closesAt = computed(() =>
  item.value.booking_closes_at
    ? Date.parse(item.value.booking_closes_at)
    : Date.parse(item.value.pickup_ends_at) - 900000,
)
const closed = computed(() => item.value.status !== 'active' || now.value >= closesAt.value)
async function book() {
  if (booked.value || closed.value || busy.value) return
  const result = await submit({ id: item.value.id, count: count.value })
  if (result) {
    booked.value = result
    await nextTick()
    confirmation.value?.focus()
  } else if (problem.value?.status === 409) {
    // The refusal means the page is out of date: show the stock that is left now
    await load()
    count.value = Math.max(1, Math.min(count.value, limit.value))
  }
}
onMounted(load)
const timer = setInterval(() => (now.value = Date.now()), 10000)
onUnmounted(() => clearInterval(timer))
</script>
<template>
  <RouterLink class="text" to="/"><ArrowLeft :size="17" />К наборам</RouterLink>
  <AsyncBoundary :pending="pending" :error="error" @retry="load">
    <article v-if="item" class="detail">
      <div :class="['food', 'pic' + photo(item.title)]"></div>
      <section class="panel">
        <p class="muted">{{ item.bakery.name }}</p>
        <h1>{{ item.title }}</h1>
        <p>{{ item.contents }}</p>
        <p class="inline"><MapPin :size="18" />{{ item.bakery.address }}</p>
        <p class="inline">
          <Clock3 :size="18" />{{ dateLabel(item.pickup_starts_at) }}, {{ timeRange(item) }} · время
          Омска
        </p>
        <section v-if="booked" class="success" role="status" tabindex="-1" ref="confirmation">
          <h2><CheckCircle :size="24" /> Бронь оформлена</h2>
          <p>Покажите код продавцу при получении</p>
          <b class="code">{{ booked.pickup_code }}</b>
          <p>
            {{ booked.bundle_count }} шт. · к оплате
            {{ money(item.reduced_price_kopecks * booked.bundle_count) }}
          </p>
          <RouterLink class="text" to="/bookings">Перейти в мои брони</RouterLink>
        </section>
        <template v-else>
          <div class="prices">
            <strong>{{ money(item.reduced_price_kopecks) }}</strong><s>{{
              money(item.regular_price_kopecks)
            }}</s>
          </div>
          <p v-if="!item.remaining" role="status">Наборы закончились</p>
          <p v-else-if="closed" role="status">Приём броней закрыт</p>
          <p v-else-if="auth.user && auth.user.role !== 'buyer'">
            Бронирование доступно покупателям.
          </p>
          <template v-else>
            <p>Осталось {{ item.remaining }} шт. · Оплата в пекарне</p>
            <p v-if="item.booking_closes_at">
              Бронь до {{ item.booking_closes_at.slice(11, 16) }} по времени Омска
            </p>
            <RouterLink
              v-if="!auth.user"
              class="pill"
              :to="{ path: '/login', query: { next: route.path } }"
              >Войти и забронировать</RouterLink
            >
            <form v-else @submit.prevent="book">
              <div class="between">
                <span>Количество</span>
                <div class="counter">
                  <button
                    type="button"
                    aria-label="Уменьшить количество"
                    :disabled="busy || count <= 1"
                    @click="count--"
                  >
                    <Minus /></button
                  ><output>{{ count }}</output
                  ><button
                    type="button"
                    aria-label="Увеличить количество"
                    :disabled="busy || count >= limit"
                    @click="count++"
                  >
                    <Plus />
                  </button>
                </div>
              </div>
              <small>{{ problem?.fields?.bundle_count }}</small>
              <ErrorNotice v-if="problem" :error="problem" @retry="book" />
              <RouterLink v-if="problem?.kind === 'active-booking-exists'" to="/bookings"
                >Мои брони</RouterLink
              >
              <button class="pill" :disabled="busy">
                {{
                  busy
                    ? 'Бронируем…'
                    : 'Забронировать за ' + money(item.reduced_price_kopecks * count)
                }}
              </button>
            </form>
          </template>
        </template>
      </section>
    </article>
  </AsyncBoundary>
</template>
