<script setup>
defineProps({ error: { type: Object, required: true }, onRetry: Function })
</script>
<template>
  <div class="error" role="alert">
    <strong>{{ error.message }}</strong>
    <small v-if="error.requestId">Код обращения · {{ error.requestId }}</small>
    <button v-if="error.retry && onRetry" type="button" class="text" @click="onRetry">
      Повторить
    </button>
  </div>
</template>
