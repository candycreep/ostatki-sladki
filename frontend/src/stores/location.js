import { defineStore } from 'pinia'
import { ref } from 'vue'
export const locations = [
  { address: 'Омск, ул. Ленина, 10', lat: 54.984857, lon: 73.367127 },
  { address: 'Омск, пр. Мира, 11', lat: 55.026402, lon: 73.290436 },
]
export const useLocation = defineStore('point', () => {
  let saved
  try {
    saved = JSON.parse(localStorage.getItem('ostatki.point'))
  } catch {
    saved = null
  }
  const point = ref(
    Number.isFinite(saved?.lat) && Number.isFinite(saved.lon) ? saved : locations[0],
  )
  function choose(value) {
    point.value = value
    localStorage.setItem('ostatki.point', JSON.stringify(value))
  }
  return { point, choose }
})
