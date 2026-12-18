<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '../stores/auth'
import ErrorNotice from '../components/ErrorNotice.vue'
const register = ref(false),
  email = ref(''),
  password = ref(''),
  busy = ref(false),
  error = ref(null)
const route = useRoute(),
  router = useRouter(),
  auth = useAuth()
async function send() {
  if (busy.value) return
  busy.value = true
  error.value = null
  try {
    await auth.login(email.value.trim(), password.value, register.value)
    const next = route.query.next
    await router.replace(
      auth.staff
        ? '/bakery'
        : typeof next === 'string' && /^\/(bookings|offers\/[a-f0-9-]+)?$/.test(next)
          ? next
          : '/',
    )
  } catch (e) {
    error.value = e
  } finally {
    busy.value = false
  }
}
function changeMode() {
  register.value = !register.value
  error.value = null
  password.value = ''
}
</script>
<template>
  <section class="panel narrow">
    <h1>{{ register ? 'Регистрация' : 'Вход' }}</h1>
    <form @submit.prevent="send">
      <label
        >Электронная почта<input
          v-model="email"
          type="email"
          required
          autocomplete="username"
          maxlength="254"
        /><small>{{ error?.fields?.email }}</small></label
      >
      <label
        >Пароль<input
          v-model="password"
          type="password"
          required
          :minlength="register ? 8 : 1"
          maxlength="256"
          :autocomplete="register ? 'new-password' : 'current-password'"
        /><small v-if="register">От 8 до 256 символов</small
        ><small>{{ error?.fields?.password }}</small></label
      >
      <ErrorNotice v-if="error" :error="error" @retry="send" />
      <button class="pill" :disabled="busy">
        {{ busy ? 'Подождите…' : register ? 'Зарегистрироваться' : 'Войти' }}
      </button>
    </form>
    <button class="text" @click="changeMode">
      {{ register ? 'У меня уже есть аккаунт' : 'Создать аккаунт покупателя' }}
    </button>
  </section>
</template>
