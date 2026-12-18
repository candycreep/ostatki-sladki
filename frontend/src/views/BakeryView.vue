<script setup>
import { ref, computed, watch } from 'vue'
import { useAuth } from '../stores/auth'
import { day, publish, issue, withdraw } from '../api/operations'
import { useLoad, useSubmit } from '../state'
import { omskDate, statuses, timeRange, money } from '../display'
import ErrorNotice from '../components/ErrorNotice.vue'
import AsyncBoundary from '../components/AsyncBoundary.vue'
const auth = useAuth(),
  date = ref(omskDate()),
  code = ref(''),
  reason = ref(''),
  selected = ref(''),
  creating = ref(false),
  notice = ref('')
const admin = computed(() => auth.user?.role === 'admin')
const { data, error, pending, load } = useLoad(() => day(date.value))
watch(
  date,
  () => {
    if (auth.staff) load()
  },
  { immediate: true },
)
const { busy, error: problem, submit } = useSubmit((body, key) => publish(body, key))
const pickup = useSubmit(issue),
  withdrawal = useSubmit((body) => withdraw(body.id, body.reason))
const newOffer = () => ({
  title: '',
  contents: '',
  regular: 350,
  reduced: 175,
  count: 4,
  start: '19:00',
  end: '21:00',
})
const draft = ref(newOffer())
async function save() {
  const d = draft.value
  const when = (time) => date.value + 'T' + time + ':00+06:00'
  const result = await submit({
    title: d.title,
    contents: d.contents,
    regular_price_kopecks: Math.round(d.regular * 100),
    reduced_price_kopecks: Math.round(d.reduced * 100),
    bundle_count: d.count,
    pickup_starts_at: when(d.start),
    pickup_ends_at: when(d.end),
  })
  if (result) {
    notice.value = 'Набор опубликован'
    creating.value = false
    draft.value = newOffer()
    await load()
  }
}
async function give() {
  notice.value = ''
  const result = await pickup.submit(code.value.trim().toUpperCase())
  if (result) {
    notice.value = 'Выдача подтверждена · ' + result.bundle_count + ' шт.'
    code.value = ''
    await load()
  }
}
async function remove() {
  if (await withdrawal.submit({ id: selected.value, reason: reason.value })) {
    notice.value = 'Бронь снята'
    selected.value = ''
    reason.value = ''
    await load()
  }
}
function selectBooking(id) {
  selected.value = id
  reason.value = ''
  withdrawal.error.value = null
}
</script>
<template>
  <h1>Кабинет пекарни</h1>
  <RouterLink v-if="!auth.staff" to="/login?next=/bakery">Войти как сотрудник</RouterLink>
  <template v-else>
    <div class="between">
      <h2>{{ auth.user.bakery.name }}</h2>
      <label>День выдачи<input type="date" v-model="date" required /></label>
    </div>
    <div class="panel">
      <form class="tools" @submit.prevent="give">
        <label
          >Код выдачи<input
            maxlength="6"
            minlength="6"
            v-model="code"
            placeholder="ABC234"
            required
          /><small>{{ pickup.error.value?.fields?.pickup_code }}</small></label
        >
        <button class="pill" :disabled="pickup.busy.value">Выдать набор</button>
        <button v-if="admin" class="text" type="button" @click="creating = !creating">
          {{ creating ? 'Закрыть форму' : 'Добавить набор' }}
        </button>
      </form>
      <ErrorNotice v-if="pickup.error.value" :error="pickup.error.value" />
      <p role="status">{{ notice }}</p>
      <form v-if="creating" @submit.prevent="save">
        <h2>Новый набор</h2>
        <label
          >Название<input v-model.trim="draft.title" required maxlength="120" /><small>{{
            problem?.fields?.title
          }}</small></label
        >
        <label
          >Состав<textarea v-model.trim="draft.contents" required maxlength="1000" /><small>{{
            problem?.fields?.contents
          }}</small></label
        >
        <div class="tools">
          <label
            >Обычная цена, ₽<input
              type="number"
              v-model="draft.regular"
              step=".01"
              min=".01"
              max="100000"
              required
            /><small>{{ problem?.fields?.regular_price_kopecks }}</small></label
          >
          <label
            >Со скидкой, ₽<input
              type="number"
              v-model="draft.reduced"
              step=".01"
              min=".01"
              max="100000"
              required
            /><small>{{ problem?.fields?.reduced_price_kopecks }}</small></label
          >
          <label
            >Наборов<input type="number" v-model="draft.count" min="1" max="50" required /><small>{{
              problem?.fields?.bundle_count
            }}</small></label
          >
        </div>
        <div class="tools">
          <label>Выдача с (Омск)<input type="time" v-model="draft.start" required /></label>
          <label>Выдача до (Омск)<input type="time" v-model="draft.end" required /></label>
        </div>
        <small>{{
          problem?.fields?.pickup_window ||
          problem?.fields?.pickup_starts_at ||
          problem?.fields?.pickup_ends_at
        }}</small>
        <ErrorNotice v-if="problem" :error="problem" @retry="save" />
        <button class="pill" :disabled="busy || !date">Опубликовать</button>
      </form>
    </div>
    <AsyncBoundary :pending="pending" :error="error" :empty="!data?.offers.length" @retry="load">
      <template #empty
        ><h2>На выбранный день наборов нет</h2>
        <button class="text" @click="load">Обновить данные</button></template
      >
      <section v-if="data">
        <h2>К выдаче · {{ data.to_collect }} шт.</h2>
        <article v-for="o in data.offers" :key="o.id" class="panel">
          <h3>{{ o.title }}</h3>
          <p>
            {{ timeRange(o) }} · {{ money(o.reduced_price_kopecks) }} · Осталось
            {{ o.remaining }} из {{ o.bundle_count }}
          </p>
          <div v-for="b in data.bookings.filter((b) => b.offer_id === o.id)" :key="b.id">
            <div class="tools">
              <strong>{{ b.pickup_code }}</strong> {{ b.bundle_count }} шт. ·
              {{ Object.hasOwn(statuses, b.status) ? statuses[b.status] : 'Статус уточняется' }}
              <button
                v-if="admin && b.status === 'created'"
                class="text"
                @click="selectBooking(b.id)"
              >
                Снять бронь
              </button>
            </div>
            <form v-if="selected === b.id" @submit.prevent="remove">
              <label
                >Причина отмены<input required maxlength="500" v-model.trim="reason" /><small>{{
                  withdrawal.error.value?.fields?.reason
                }}</small></label
              >
              <ErrorNotice v-if="withdrawal.error.value" :error="withdrawal.error.value" />
              <div class="tools">
                <button class="pill" :disabled="!reason || withdrawal.busy.value">
                  Подтвердить снятие</button
                ><button type="button" class="text" @click="selected = ''">Назад</button>
              </div>
            </form>
          </div>
        </article>
      </section>
    </AsyncBoundary>
  </template>
</template>
