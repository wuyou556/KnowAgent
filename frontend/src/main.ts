import { createApp } from 'vue'
import { ElCard, ElEmpty, ElTag } from 'element-plus'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './app/router'
import './styles/tokens.css'
import './styles/base.css'
import './styles/layout.css'

createApp(App)
  .use(router)
  .component('ElCard', ElCard)
  .component('ElEmpty', ElEmpty)
  .component('ElTag', ElTag)
  .mount('#app')
