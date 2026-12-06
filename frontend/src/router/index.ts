import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import TranscriptReviewView from '@/views/TranscriptReviewView.vue'
import VersionCompareView from '@/views/VersionCompareView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/transcript/review', name: 'transcript-review', component: TranscriptReviewView },
    { path: '/version_diff/compare', name: 'version-compare', component: VersionCompareView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
