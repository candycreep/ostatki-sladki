<script setup>
import ErrorNotice from './ErrorNotice.vue'
defineProps({ pending: Boolean, error: Object, empty: Boolean })
defineEmits(['retry'])
</script>
<template>
  <div v-if="pending" class="blank" role="status">Загружаем…</div>
  <ErrorNotice v-else-if="error" :error="error" @retry="$emit('retry')" />
  <div v-else-if="empty" class="blank"><slot name="empty" /></div>
  <slot v-else />
</template>
