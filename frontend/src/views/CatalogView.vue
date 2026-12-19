<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowDownUp, ChevronDown, MapPin } from 'lucide-vue-next'
import { useLocation } from '../stores/location'
import { nearby } from '../api/operations'
import { useLoad } from '../state'
import OfferCard from '../components/OfferCard.vue'
import AsyncBoundary from '../components/AsyncBoundary.vue'
const place = useLocation(),
  radius = ref(2000),
  sort = ref('near'),
  category = ref('Все наборы')
const filters = ['Все наборы', 'Сладкое', 'Несладкое', 'Хлеб']
function kind(title) {
  if (/хлеб|батон|багет/i.test(title)) return 'Хлеб'
  if (/киш|пирожк|неслад|сыро|сыром|мяс|капуст|сытн/i.test(title)) return 'Несладкое'
  return 'Сладкое'
}
const { data, pending, error, load } = useLoad(() => nearby(place.point, radius.value))
watch([() => place.point, radius], load, { immediate: true })
const cards = computed(() => {
  const items = (data.value?.items || []).filter(
    ({ offer }) => category.value === filters[0] || kind(offer.title) === category.value,
  )
  if (sort.value === 'price')
    items.sort((a, b) => a.offer.reduced_price_kopecks - b.offer.reduced_price_kopecks)
  if (sort.value === 'time')
    items.sort((a, b) => Date.parse(a.offer.pickup_ends_at) - Date.parse(b.offer.pickup_ends_at))
  return items
})
function clear() {
  category.value = filters[0]
  if (!radius.value) load()
  else radius.value = 0
}
</script>
<template>
  <section class="hero">
    <h1>Выпечка рядом<br />со скидкой</h1>
    <p>
      Забронируйте набор из местной пекарни<br class="desktop" />
      и заберите его в конце дня.
    </p>
  </section>
  <section aria-labelledby="heading">
    <div class="between section-head">
      <h2 id="heading">Наборы рядом</h2>
      <div class="tools">
        <label class="select"
          ><MapPin :size="17" aria-hidden="true" /><select
            aria-label="Радиус поиска"
            v-model="radius"
          >
            <option :value="1000">До 1 км</option>
            <option :value="2000">До 2 км</option>
            <option :value="5000">До 5 км</option>
            <option :value="0">Весь Омск</option></select
          ><ChevronDown :size="16"
        /></label>
        <label class="select"
          ><ArrowDownUp :size="17" aria-hidden="true" /><select
            aria-label="Сортировка"
            v-model="sort"
          >
            <option value="near">Сначала ближе</option>
            <option value="price">Сначала дешевле</option>
            <option value="time">Скоро закроются</option></select
          ><ChevronDown :size="16"
        /></label>
      </div>
    </div>
    <div class="chips" role="group" aria-label="Категории наборов">
      <button
        v-for="item in filters"
        :key="item"
        :aria-pressed="category === item"
        @click="category = item"
      >
        {{ item }}
      </button>
    </div>
    <AsyncBoundary :pending="pending" :error="error" :empty="!cards.length" @retry="load">
      <template #empty
        ><h3>
          {{
            category === filters[0] ? 'Рядом пока ничего нет' : 'В этой категории пока нет наборов'
          }}
        </h3>
        <button class="pill" @click="clear">
          {{
            radius || category !== filters[0] ? 'Посмотреть все наборы города' : 'Обновить список'
          }}
        </button></template
      >
      <div class="grid">
        <OfferCard
          v-for="item in cards"
          :key="item.offer.id"
          :offer="item.offer"
          :meters="item.distance_m"
        />
      </div>
    </AsyncBoundary>
  </section>
</template>
