<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from "vue";
import { Play, Pause } from "lucide-vue-next";
const props = defineProps({ src: String });
const el = ref(),
  current = ref(0),
  duration = ref(0),
  playing = ref(false),
  bad = ref(false),
  speed = ref(1),
  wave = ref([]);
const time = (s) =>
  [Math.floor(s / 60), Math.floor(s % 60)]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
function seek(t) {
  if (duration.value) {
    el.value.currentTime = t;
    current.value = t;
  }
}
defineExpose({ seek });
const controller = new AbortController();
onBeforeUnmount(() => {
  controller.abort();
  el.value?.pause();
});
onMounted(async () => {
  try {
    const res = await fetch(props.src, { signal: controller.signal });
    if (!res.ok) throw Error();
    const b = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(
      await res.arrayBuffer(),
    );
    const a = b.getChannelData(0),
      n = Math.floor(a.length / 96),
      bars = [];
    for (let i = 0; i < 96; i++) {
      let sum = 0;
      for (let j = 0; j < n; j += 10) sum += a[i * n + j] ** 2;
      bars.push(Math.sqrt(sum / n));
    }
    const max = Math.max(...bars) || 1;
    wave.value = bars.map((x) => Math.max(6, Math.round((100 * x) / max)));
  } catch {
    if (!duration.value) bad.value = true;
  }
});
</script>
<template>
  <audio
    ref="el"
    :src="src"
    preload="metadata"
    @error="bad = true"
    @loadedmetadata="
      duration = el.duration;
      bad = false;
    "
    @timeupdate="current = el.currentTime"
    @playing="playing = true"
    @pause="playing = false"
  />
  <div class="audio" v-if="!bad">
    <button
      class="play"
      :aria-label="playing ? '暂停' : '播放录音'"
      @click="playing ? el.pause() : el.play()"
    >
      <Pause v-if="playing" /><Play v-else />
    </button>
    <div class="wave">
      <i
        v-for="(w, i) in wave"
        :style="{
          height: w + '%',
          background: i / 96 < current / duration ? '#624bea' : '',
        }"
      /><input
        type="range"
        min="0"
        :max="duration"
        :value="current"
        @input="seek(+$event.target.value)"
        aria-label="录音进度"
      />
    </div>
    <small>{{ time(current) }} / {{ time(duration) }}</small>
    <button
      class="speed"
      @click="
        speed = speed === 2 ? 1 : speed + 0.25;
        el.playbackRate = speed;
      "
    >
      {{ speed }}×
    </button>
  </div>
  <div class="muted" v-else>未关联本地音频</div>
</template>
