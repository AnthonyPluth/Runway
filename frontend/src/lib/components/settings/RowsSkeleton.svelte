<!-- What a Settings tab shows while its data comes: shaped like what's coming, a grouped list of rows. -->
<div role="status" aria-busy="true">
  <span class="sr-only">Loading…</span>
  <div class="group-list" aria-hidden="true" style:--inset="3.75rem">
    {#each [0, 1, 2, 3, 4] as i (i)}
      <div class="cell">
        <div class="size-8 shrink-0 animate-pulse rounded-lg bg-muted motion-reduce:animate-none"></div>
        <div class="flex min-w-0 flex-1 flex-col gap-1.5">
          <div class="h-3.5 animate-pulse rounded bg-muted motion-reduce:animate-none" style:width={`${[44, 36, 52, 30, 40][i]}%`}></div>
          <div class="h-3 w-1/4 animate-pulse rounded bg-muted/60 motion-reduce:animate-none"></div>
        </div>
        <div class="h-3.5 w-16 shrink-0 animate-pulse rounded bg-muted motion-reduce:animate-none"></div>
      </div>
    {/each}
  </div>
</div>
