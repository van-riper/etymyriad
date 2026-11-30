<script lang="ts">
  import { onMount, onDestroy, untrack } from 'svelte';
  import { select } from 'd3-selection';
  import { zoom as d3zoom, zoomIdentity } from 'd3-zoom';
  import type { D3ZoomEvent } from 'd3-zoom';
  import { toast } from 'svelte-sonner';
  import {
    layoutTree,
    MARKER_HEIGHT,
    NODE_WIDTH,
    primaryRelType,
    type OverflowNode,
  } from './layout';
  import { mergeTreeExpansion, type TreeExpansion } from './mergeExpansion';
  import { computeFitTransform, FLOOR_SCALE } from './zoomFit';
  import { displayHeadword } from './headword';
  import { apiFetch } from '../shared/apiFetch';
  import { REL_TYPE_LABELS } from '../shared/types';
  import type { EtymRelType, TreeNode, TreeSlice } from '../shared/types';

  let {
    slice,
    onnodeclick,
    onnodedblclick,
  }: {
    slice: TreeSlice;
    onnodeclick: (node: TreeNode) => void;
    onnodedblclick: (node: TreeNode) => void;
  } = $props();

  // A local, growable copy of the prop: expanding a "+N more" fetches
  // more of the tree and merges it in, which the prop itself can't
  // hold since it's owned by the page load. Reset on
  // every new slice, since a prior focus word's expansions have no
  // bearing on the new one. syncedForSlice is a plain (non-reactive)
  // reference, not $state: wrapping it in $state would proxy the
  // assigned slice, so it could never again compare equal to the raw
  // prop and this effect would retrigger itself forever.
  let currentSlice = $state(untrack(() => slice));
  let expandedParents = $state(new Set<number>());
  let syncedForSlice: TreeSlice | undefined;
  // Consumed by the re-fit effect below to toast "too many nodes"
  // exactly once per focus-word navigation, not on every later re-fit
  // (e.g. expanding a capped fan-out also changes layout.viewBox).
  let pendingFitToast = false;
  $effect(() => {
    if (slice !== syncedForSlice) {
      syncedForSlice = slice;
      currentSlice = slice;
      expandedParents = new Set();
      pendingFitToast = true;
    }
  });

  const layout = $derived(layoutTree(currentSlice, expandedParents));

  // Reveals a capped parent's overflow. If every overflowed child is
  // already present in currentSlice (the server never capped the
  // fetch itself, or everything's already been fetched by an earlier
  // expand), there's nothing to fetch: just lift the local cap. If
  // the server reported more than what's present, some of it was
  // never fetched at all; fetch exactly that next batch,
  // scoped to this parent, rather than re-fetching anything already
  // known.
  async function expandOverflow(entry: OverflowNode) {
    const hasUnfetched = (currentSlice.overflow ?? []).some(
      (o) => o.parentId === entry.parentId && o.direction === entry.direction,
    );
    if (!hasUnfetched) {
      expandedParents = new Set([...expandedParents, entry.parentId]);
      return;
    }

    const parent = currentSlice.nodes.find((n) => n.id === entry.parentId);
    if (!parent) return;

    const knownChildIds =
      entry.direction === 'descendant'
        ? currentSlice.edges
            .filter((e) => e.srcId === entry.parentId)
            .map((e) => e.dstId)
        : currentSlice.edges
            .filter((e) => e.dstId === entry.parentId)
            .map((e) => e.srcId);

    const qs = new URLSearchParams({
      dir: entry.direction,
      depth: String(parent.depth),
      ...(knownChildIds.length > 0 && { exclude: knownChildIds.join(',') }),
      ...(entry.parentId === currentSlice.focusId &&
        currentSlice.section && { section: String(currentSlice.section) }),
    });

    try {
      const response = await apiFetch(
        `/api/trees/${entry.parentId}/expand?${qs}`,
      );
      if (!response.ok) return;
      const expansion = (await response.json()) as TreeExpansion;
      currentSlice = mergeTreeExpansion(
        currentSlice,
        entry.parentId,
        entry.direction,
        expansion,
      );
      expandedParents = new Set([...expandedParents, entry.parentId]);
    } catch (err) {
      console.error('Failed to expand tree node:', err);
    }
  }

  // Browsers fire `click` before `dblclick`, so a same-node
  // double-click would otherwise flash the detail panel open right
  // before onnodedblclick navigates away. Delay the single-click
  // action by the platform dblclick threshold and let a following
  // dblclick cancel it.
  const DBLCLICK_THRESHOLD_MS = 300;
  let pendingClick: ReturnType<typeof setTimeout> | undefined;

  function handleNodeClick(node: TreeNode) {
    clearTimeout(pendingClick);
    pendingClick = setTimeout(() => onnodeclick(node), DBLCLICK_THRESHOLD_MS);
  }

  function handleNodeDblClick(node: TreeNode) {
    clearTimeout(pendingClick);
    onnodedblclick(node);
  }

  let svgEl: SVGSVGElement;
  let transform = $state(zoomIdentity);
  // Mirrors svgEl's actual laid-out size. A single clientWidth/
  // clientHeight read at mount can catch the container before its
  // layout has settled (e.g. mid-CSS-load) and render shrunken into
  // the top-left corner; ResizeObserver re-measures whenever the real
  // size changes, not just once.
  let containerWidth = $state(0);
  let containerHeight = $state(0);
  // The fitted transform needs a measured container, so it can't exist
  // until the client has hydrated. Until then the browser fits the tree
  // itself off a viewBox (centered by the default preserveAspectRatio),
  // instead of painting the server's identity transform clipped into
  // the top-left corner. Dropped in the same update that applies the
  // real transform, since the two ways of fitting would compound.
  let hasFitTransform = $state(false);
  const fallbackViewBox = $derived(
    `${layout.viewBox.minX} ${layout.viewBox.minY} ` +
      `${layout.viewBox.width} ${layout.viewBox.height}`,
  );
  // 8 is how far a user can zoom in by hand, separate from
  // computeFitTransform's own (much lower) auto-fit ceiling.
  const zoomBehavior = d3zoom<SVGSVGElement, unknown>().scaleExtent([
    FLOOR_SCALE,
    8,
  ]);

  onMount(() => {
    const measure = () => {
      containerWidth = svgEl.clientWidth;
      containerHeight = svgEl.clientHeight;
    };
    measure();
    const resizeObserver = new ResizeObserver(measure);
    resizeObserver.observe(svgEl);

    // d3-zoom's default extent reads the svg's viewBox/width.baseVal,
    // which we don't set (the zoom-layer's own transform handles all
    // scaling) and jsdom doesn't implement for an attribute-less
    // <svg>, so extent is derived from clientWidth/clientHeight
    // directly instead of the SVG geometry properties.
    zoomBehavior.extent(function (this: SVGSVGElement) {
      return [
        [0, 0],
        [this.clientWidth, this.clientHeight],
      ] as [[number, number], [number, number]];
    });
    zoomBehavior.on(
      'zoom',
      (event: D3ZoomEvent<SVGSVGElement, unknown>) =>
        (transform = event.transform),
    );
    // d3-zoom binds its own double-click-to-zoom handler by default,
    // which calls stopImmediatePropagation and would otherwise
    // swallow a node's dblclick before it bubbles to the delegated
    // onnodedblclick listener.
    select(svgEl).call(zoomBehavior).on('dblclick.zoom', null);

    return () => resizeObserver.disconnect();
  });

  onDestroy(() => {
    select(svgEl).on('.zoom', null);
    clearTimeout(pendingClick);
  });

  // Re-fit whenever the focus word changes (a new layout) or the
  // container's measured size changes, clamped so a tree too large to
  // fit at FLOOR_SCALE starts partly off-screen rather than shrinking
  // further. Pan/zoom reaches the rest.
  $effect(() => {
    if (!svgEl || containerWidth === 0 || containerHeight === 0) return;
    const fit = computeFitTransform(
      layout.viewBox,
      containerWidth,
      containerHeight,
    );
    zoomBehavior.transform(
      select(svgEl),
      zoomIdentity.translate(fit.x, fit.y).scale(fit.k),
    );
    hasFitTransform = true;
    if (pendingFitToast) {
      pendingFitToast = false;
      if (fit.clamped) {
        toast.info(
          'This tree has too many nodes to fit on screen. Pan or zoom to see the rest.',
        );
      }
    }
  });

  const EDGE_LABEL_HEIGHT = 16;
  const EDGE_LABEL_MIN_WIDTH = 28;
  const EDGE_LABEL_CHAR_WIDTH = 6;

  function edgeLabelWidth(abbr: string): number {
    return Math.max(
      EDGE_LABEL_MIN_WIDTH,
      abbr.length * EDGE_LABEL_CHAR_WIDTH + 14,
    );
  }

  // Groups relTypes that share a distinct label color: the common
  // ancestor->descendant word-formation types (inherited, derived,
  // root, affix, compound, surface_analysis) stay neutral, since
  // they're the majority of edges and don't need to stand out.
  const REL_TYPE_GROUP: Partial<Record<EtymRelType, string>> = {
    borrowed: 'borrowing',
    learned_borrowing: 'borrowing',
    semi_learned_borrowing: 'borrowing',
    calque: 'borrowing',
    semantic_loan: 'borrowing',
    transliteration: 'borrowing',
    influence: 'weak',
    mention: 'weak',
  };
</script>

<svg
  bind:this={svgEl}
  role="img"
  aria-label="Etymology tree"
  viewBox={hasFitTransform ? undefined : fallbackViewBox}
>
  <defs>
    <marker
      id="arrow-tree"
      viewBox="0 0 10 10"
      refX="10"
      refY="5"
      markerWidth="6"
      markerHeight="6"
      orient="auto"
    >
      <path class="arrowhead tree" d="M0,0 L10,5 L0,10 Z" />
    </marker>
  </defs>
  <g
    class="zoom-layer"
    transform="translate({transform.x},{transform.y}) scale({transform.k})"
  >
    {#each layout.edges as edge (edge.srcId + ':' + edge.dstId)}
      {@const src = layout.nodes.find((n) => n.id === edge.srcId)}
      {@const dst = layout.nodes.find((n) => n.id === edge.dstId)}
      {#if src && dst && edge.path && edge.labelPosition}
        {@const relType = primaryRelType(edge.relTypes)}
        {@const label = REL_TYPE_LABELS[relType]}
        {@const labelWidth = edgeLabelWidth(label.abbr)}
        {@const relGroup = REL_TYPE_GROUP[relType]}
        <path
          class="edge tree"
          class:unstated={edge.srcSectionUnstated}
          d={edge.path}
          marker-end="url(#arrow-tree)"
        />
        <foreignObject
          class="edge-label"
          x={edge.labelPosition.x - labelWidth / 2}
          y={edge.labelPosition.y - EDGE_LABEL_HEIGHT / 2}
          width={labelWidth}
          height={EDGE_LABEL_HEIGHT}
        >
          <div
            xmlns="http://www.w3.org/1999/xhtml"
            class="edge-label-inner"
            class:rel-borrowing={relGroup === 'borrowing'}
            class:rel-weak={relGroup === 'weak'}
          >
            <abbr
              title={edge.srcSectionUnstated
                ? `${label.full}; source etymology not stated`
                : label.full}
            >
              {label.abbr}
            </abbr>
          </div>
        </foreignObject>
      {/if}
    {/each}
    {#each layout.nodes as node (node.id)}
      <g
        class="node"
        class:focus={node.isFocus}
        class:redlink={node.isRedlink}
        role="button"
        tabindex="0"
        aria-label={node.label}
        onclick={() => handleNodeClick(node)}
        ondblclick={() => handleNodeDblClick(node)}
        onkeydown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') onnodeclick(node);
        }}
      >
        <rect
          x={node.x - NODE_WIDTH / 2}
          y={node.y - node.height / 2}
          width={NODE_WIDTH}
          height={node.height}
          rx="6"
        />
        <foreignObject
          x={node.x - NODE_WIDTH / 2}
          y={node.y - node.height / 2}
          width={NODE_WIDTH}
          height={node.height}
        >
          <div xmlns="http://www.w3.org/1999/xhtml" class="card">
            <div class="lang-name">{node.langName}</div>
            <div class="headword">
              {displayHeadword(node.headword, node.isReconstructed)}
            </div>
            {#if node.gloss}
              <div class="gloss">{node.gloss}</div>
            {/if}
          </div>
        </foreignObject>
      </g>
    {/each}
    {#each layout.overflow as entry (`${entry.parentId}:${entry.direction}`)}
      <g
        class="node overflow"
        role="button"
        tabindex="0"
        onclick={() => expandOverflow(entry)}
        onkeydown={(event) => {
          if (event.key !== 'Enter' && event.key !== ' ') return;
          expandOverflow(entry);
        }}
      >
        <rect
          x={entry.x - NODE_WIDTH / 2}
          y={entry.y - MARKER_HEIGHT / 2}
          width={NODE_WIDTH}
          height={MARKER_HEIGHT}
          rx="6"
        />
        <text
          x={entry.x}
          y={entry.y}
          text-anchor="middle"
          dominant-baseline="middle"
        >
          {entry.label}
        </text>
      </g>
    {/each}
  </g>
</svg>

<style>
  svg {
    display: block;
    width: 100%;
    height: 100%;
    overflow: visible;
    cursor: grab;
    touch-action: none;
  }
  .edge {
    stroke: var(--tx-2);
    stroke-width: 1.5;
    fill: none;
  }
  .edge.unstated {
    stroke-dasharray: 4 3;
  }
  .arrowhead.tree {
    fill: var(--tx-2);
  }
  .edge-label {
    pointer-events: none;
    overflow: visible;
  }
  .edge-label-inner {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    height: 100%;
    font-size: 0.625rem;
    color: var(--tx-2);
    background: var(--bg);
    border: 1px solid var(--tx-3);
    border-radius: 999px;
    box-shadow: 0 0 0 2px var(--bg);
  }
  .edge-label-inner.rel-borrowing {
    border-color: var(--rel-borrowing);
  }
  .edge-label-inner.rel-weak {
    border-color: var(--rel-weak);
  }
  .edge-label-inner abbr {
    pointer-events: auto;
    text-decoration: none;
    cursor: help;
  }
  .node {
    cursor: pointer;
  }
  .node rect {
    fill: var(--bg-2);
    stroke: var(--ui-border);
    stroke-width: 1px;
  }
  .node text {
    fill: var(--tx);
    font-size: 0.75rem;
  }
  /* Sizes here must match nodeMetrics.ts's card metrics. */
  .card {
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-sizing: border-box;
    height: 100%;
    padding: 6px 8px;
    color: var(--tx);
    text-align: center;
    overflow-wrap: anywhere;
  }
  .lang-name {
    font-size: 0.625rem;
    line-height: 12px;
    color: var(--tx-2);
  }
  .headword {
    font-size: 0.9375rem;
    line-height: 18px;
  }
  .gloss {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    font-size: 0.6875rem;
    line-height: 14px;
    color: var(--tx-2);
  }
  .node.focus rect {
    fill: var(--focus);
    stroke: var(--focus);
  }
  .node.focus .card,
  .node.focus .lang-name,
  .node.focus .gloss {
    color: var(--bg);
  }
  .node.overflow rect {
    fill: none;
    stroke-dasharray: 4 3;
  }
  .node.overflow text {
    fill: var(--tx-2);
  }
  .node.redlink rect {
    stroke: var(--danger);
    stroke-width: 2px;
  }
</style>
