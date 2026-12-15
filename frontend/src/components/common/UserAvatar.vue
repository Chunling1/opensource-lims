<script setup lang="ts">
import { computed, ref, watch } from 'vue'
const props = defineProps<{ src?: string }>()
const failed = ref(false)
const placeholderFailed = ref(false)
const placeholder = import.meta.env.BASE_URL + 'users/user-dummy-img.jpg'
watch(() => props.src, () => { failed.value = false })
const hasImage = computed(() => !failed.value && !!props.src && !props.src.includes('user-dummy-img'))
</script>

<template>
  <img v-if="hasImage || !placeholderFailed" :src="hasImage ? props.src : placeholder" alt="用户头像" class="avatar avatar-sm object-fit-cover" @error="hasImage ? failed = true : placeholderFailed = true" />
  <span v-else class="avatar avatar-sm bg-primary-lt text-primary rounded-circle d-inline-flex align-items-center justify-content-center" aria-hidden="true">
    <i class="ti ti-user fs-4"></i>
  </span>
</template>
