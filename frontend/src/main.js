import { createApp, nextTick } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import CatalogView from './views/CatalogView.vue'
import '@fontsource-variable/manrope'
import '@fontsource/lora/cyrillic-700.css'
import '@fontsource/lora/latin-700.css'
import './style.css'
const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: CatalogView },
    { path: '/offers/:id', component: () => import('./views/OfferView.vue') },
    { path: '/login', component: () => import('./views/LoginView.vue') },
    { path: '/bookings', component: () => import('./views/BookingsView.vue') },
    { path: '/bakery', component: () => import('./views/BakeryView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: (_, __, saved) => saved || { top: 0 },
})
router.afterEach(() =>
  nextTick(() => document.querySelector('main')?.focus({ preventScroll: true })),
)
createApp(App).use(createPinia()).use(router).mount('#app')
