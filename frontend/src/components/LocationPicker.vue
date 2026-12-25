<script setup>
import { ref } from 'vue'
import { X, MapPin } from 'lucide-vue-next'
import { locations, useLocation } from '../stores/location'
import { locate } from '../api/operations'
import ErrorNotice from './ErrorNotice.vue'
const dialog = ref(null),
  query = ref(''),
  error = ref(null),
  busy = ref(false)
const place = useLocation()
let revision = 0
function open() {
  query.value = place.point.address
  error.value = null
  dialog.value.showModal()
}
defineExpose({ open })
function choose(value) {
  place.choose(value)
  dialog.value.close()
}
async function lookup() {
  const attempt = ++revision
  busy.value = true
  error.value = null
  try {
    const known = locations.find(
      (p) => p.address.toLowerCase() === query.value.trim().toLowerCase(),
    )
    if (known) return choose(known)
    const address = query.value.trim()
    const found = await locate(/^омск[, ]/i.test(address) ? address : 'Омск, ' + address)
    if (attempt === revision)
      choose({ address: found.address, lat: found.latitude, lon: found.longitude })
  } catch (e) {
    if (attempt === revision) error.value = e
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <dialog ref="dialog" aria-labelledby="place-title" @close="revision++">
    <button class="close" aria-label="Закрыть" @click="dialog.close()"><X /></button>
    <h2 id="place-title">Где искать выпечку?</h2>
    <form @submit.prevent="lookup">
      <label
        >Улица и дом в Омске<input
          v-model="query"
          required
          maxlength="200"
          autocomplete="street-address"
        /><small>{{ error?.fields?.query }}</small></label
      >
      <ErrorNotice v-if="error" :error="error" @retry="lookup" />
      <button class="pill" :disabled="busy || !query.trim()">Показать рядом</button>
    </form>
    <p>Или выберите точку выдачи</p>
    <button v-for="p in locations" :key="p.address" class="text" @click="choose(p)">
      <MapPin :size="17" />{{ p.address }}
    </button>
  </dialog>
</template>
