import { createRouter, createWebHistory } from 'vue-router'
import NewDownload from './views/NewDownload.vue'
import Tasks from './views/Tasks.vue'
import Library from './views/Library.vue'
import Captures from './views/Captures.vue'
import Settings from './views/Settings.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'new', component: NewDownload },
    { path: '/tasks', name: 'tasks', component: Tasks },
    { path: '/library', name: 'library', component: Library },
    { path: '/captures', name: 'captures', component: Captures },
    { path: '/settings', name: 'settings', component: Settings },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
