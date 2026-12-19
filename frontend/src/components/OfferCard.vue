<script setup>
import { ArrowUpRight, Clock3, MapPin } from 'lucide-vue-next'
import { money, distance, photo, dateLabel, timeRange } from '../display'
defineProps({ offer: { type: Object, required: true }, meters: Number })
</script>
<template>
  <RouterLink :to="'/offers/' + offer.id" class="card">
    <div :class="['food', 'pic' + photo(offer.title)]">
      <span class="discount"
        >−{{
          Math.round((1 - offer.reduced_price_kopecks / offer.regular_price_kopecks) * 100)
        }}%</span
      >
      <span class="left">{{ offer.remaining }} шт.</span>
    </div>
    <div class="inside">
      <div class="between muted">
        <span>{{ offer.bakery.name }}</span><span class="inline"
          ><MapPin :size="15" aria-hidden="true" />{{ distance(meters) }}</span
        >
      </div>
      <h3>{{ offer.title }}</h3>
      <div class="inline muted">
        <Clock3 :size="16" aria-hidden="true" />{{ dateLabel(offer.pickup_starts_at) }},
        {{ timeRange(offer) }}
      </div>
      <div class="prices">
        <strong>{{ money(offer.reduced_price_kopecks) }}</strong><s>{{
          money(offer.regular_price_kopecks)
        }}</s
        ><span class="go"><ArrowUpRight aria-hidden="true" :size="21" /></span>
      </div>
    </div>
  </RouterLink>
</template>
