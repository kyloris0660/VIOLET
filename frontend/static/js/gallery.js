class Gallery extends BaseGallery {
    constructor() {
        super({
            gridSelector: '#gallery-grid',
            defaultSort: 'uploaded_at'
        });

        if (this.elements.grid) {
            this.init();
        }
    }

    init() {
        this.initCommon();

        // Get page from URL
        this.currentPage = parseInt(this.getUrlParam('page', 1));

        this.loadContent();
    }

    async loadContent() {
        if (this.isLoading) return;

        this.isLoading = true;
        this.stopFirstScreen?.();
        const timing = document.getElementById('v-latency');
        if (timing) {
            timing.textContent = '';
            timing.removeAttribute('title');
        }
        this.showLoading();

        // Clear gallery for new page
        this.elements.grid.innerHTML = '';
        this.tagCounts.clear();

        try {
            // Construct params explicitly to ensure clean API call
            const apiParams = new URLSearchParams();

            // 1. Basic pagination and filters
            apiParams.set('page', this.currentPage);

            // 2. Content class filter
            const contentClassMap = {
                'anime_unknown': 'anime,unknown',
                'anime': 'anime',
                'illustration': 'illustration',
                'non_anime': 'non_anime',
                'unknown': 'unknown'
            };
            if (this.currentContentClass && this.currentContentClass !== 'all') {
                const mapped = contentClassMap[this.currentContentClass];
                if (mapped) {
                    apiParams.set('content_class', mapped);
                }
            }

            // 3. Handle Search vs Browse
            const urlParams = new URLSearchParams(window.location.search);
            const searchQuery = urlParams.get('q');
            const sourceAssertions = urlParams.getAll('source_assertion').filter(Boolean);
            const sourceTags = urlParams.getAll('source_tag').filter(Boolean);
            const includeSourceNeedsReview = urlParams.get('include_source_needs_review') === '1';
            const hasSourceFilters = sourceAssertions.length > 0 || sourceTags.length > 0;
            const hasExplicitSortParams = urlParams.has('sort') || urlParams.has('order');

            let endpoint = '/api/media/';

            // Combine URL search query with custom filter
            let combinedQuery = '';
            if (searchQuery) combinedQuery = searchQuery;
            if (this.currentCustomFilter) {
                combinedQuery = combinedQuery ? `${combinedQuery} ${this.currentCustomFilter}` : this.currentCustomFilter;
            }

            if (combinedQuery || hasSourceFilters) {
                endpoint = '/api/search';
                if (combinedQuery) {
                    apiParams.set('q', combinedQuery);
                }
                sourceAssertions.forEach(value => apiParams.append('source_assertion', value));
                sourceTags.forEach(value => apiParams.append('source_tag', value));
                if (includeSourceNeedsReview) {
                    apiParams.set('include_source_needs_review', '1');
                }
            }

            const currentSort = this.getSortValue();
            const currentOrder = this.getOrderValue();
            const isDefaultSort = currentSort === this.options.defaultSort && currentOrder === this.options.defaultOrder;
            if (endpoint !== '/api/search' || hasExplicitSortParams || !isDefaultSort || hasSourceFilters) {
                apiParams.set('sort', currentSort);
                apiParams.set('order', currentOrder);
            }

            console.log('Loading gallery:', endpoint, apiParams.toString());

            const start = performance.now();
            const response = await fetch(`${endpoint}?${apiParams.toString()}`, {
                credentials: 'include'
            });

            if (!response.ok) {
                const error = await response.json().catch(() => ({ detail: `HTTP ${response.status}` }));
                throw new Error(error.detail || `HTTP ${response.status}`);
            }

            const data = await response.json();
            const received = performance.now();
            this.totalPages = data.pages || 1;
            window.dispatchEvent(new CustomEvent('violet:results',{detail:{total:data.total ?? data.items?.length ?? 0,empty:!data.items?.length}}));
            this.renderSourceSearchSummary(data, combinedQuery, sourceAssertions, sourceTags, includeSourceNeedsReview);

            if (data.items && data.items.length > 0) {
                this.processTagCounts(data.items);
                this.renderItems(data.items);
                this.reportFirstScreen(start, received);
                await this.renderPopularTags();
                this.renderPagination();
            } else if (this.currentPage === 1) {
                this.showEmptyState((searchQuery || hasSourceFilters) ? window.i18n.t('gallery.no_results_found') : window.i18n.t('gallery.no_media_found'));
            }

        } catch (error) {
            console.error('Error loading gallery:', error);
            this.showError(error.message);
            window.dispatchEvent(new CustomEvent('violet:results',{detail:{error:true}}));
        } finally {
            this.isLoading = false;
            this.hideLoading();
        }
    }

    reportFirstScreen(start, received) {
        const box = document.getElementById('v-latency');
        if (!box || this.currentPage !== 1) return;
        const grid = this.elements.grid;
        const requestMs = Math.round(received - start);
        const rendered = performance.now();
        const renderMs = Math.round(rendered - received);
        // Per-view diagnostics only. No identifiers or query strings are retained.
        let queued = rendered;
        let delayed = 0;
        box.textContent = '';
        box.removeAttribute('title');
        // The grid is usable only once its visible thumbnails are decoded and painted.
        // The gallery marks a preview loaded after decode and paint. Coalesce
        // those changes into one frame instead of polling every thumbnail.
        let frame;
        const schedule = () => {
            if (frame == null) {
                queued = performance.now();
                frame = requestAnimationFrame(sample);
            }
        };
        const changes = new MutationObserver(schedule);
        const stop = () => {
            changes.disconnect();
            clearTimeout(deadline);
            if (frame != null) cancelAnimationFrame(frame);
            window.removeEventListener('resize', schedule);
            document.removeEventListener('scroll', schedule, true);
            this.stopFirstScreen = null;
        };
        const sample = () => {
            frame = null;
            if (!box.isConnected || !grid.isConnected) return stop();
            const tick = performance.now();
            delayed += Math.max(0, tick - queued - 25);
            const images = [...grid.querySelectorAll('.gallery-item img')].filter(img => {
                const rect = img.getBoundingClientRect();
                return rect.width > 0 && rect.bottom > 0 && rect.top < window.innerHeight;
            });
            const pending = !images.length || images.some(img => !img.classList.contains('loaded'));
            if (pending && tick - start < 20000) return;
            stop();
            const missing = images.filter(img => !img.naturalWidth || img.src.includes('/no-thumbnail')).length;
            const result = pending ? '等候缩略图' : missing ? missing+' 张预览不可用' :
                '首屏 '+Math.round(performance.now()-start)+' ms';
            box.textContent = '请求 '+requestMs+' ms · '+result;
            const loaded = images.filter(img => img.complete && img.naturalWidth > 0 &&
                img.classList.contains('loaded') && !img.src.includes('/no-thumbnail')).length;
            box.title = '列表渲染 '+renderMs+' ms · 等待可见预览 '+Math.round(tick-rendered)+
                ' ms（含调度延后约 '+Math.round(delayed)+' ms）· 已载入 '+loaded+'/'+images.length;
        };
        const deadline = setTimeout(schedule, Math.max(0, 20001 - (rendered-start)));
        this.stopFirstScreen = stop;
        changes.observe(grid, {subtree:true, attributes:true, attributeFilter:['class']});
        window.addEventListener('resize', schedule);
        document.addEventListener('scroll', schedule, true);
        schedule();
    }

    renderItems(items) {
        items.forEach(item => {
            const element = this.createGalleryItem(item);
            this.elements.grid.appendChild(element);
        });
    }

    escapeHtml(str) {
        if (str === null || str === undefined) return '';
        const div = document.createElement('div');
        div.textContent = String(str);
        return div.innerHTML;
    }

    parseQueryChipTokens(query) {
        const terms = [];
        const pattern = /(-?)(?:([A-Za-z0-9_]+):)?("[^"]*"|[^\s"]+)/g;
        let match;
        while ((match = pattern.exec(query || '')) !== null) {
            if (match[2]) continue;
            const raw = match[0];
            const value = match[3].replace(/^"|"$/g, '');
            terms.push({
                raw,
                label: `${match[1] || ''}${value}`,
            });
        }
        return terms;
    }

    compactList(values, fallback = '-') {
        const clean = (values || []).filter(Boolean).map(value => String(value));
        if (!clean.length) return fallback;
        const visible = clean.slice(0, 4).join(', ');
        return clean.length > 4 ? `${visible} +${clean.length - 4}` : visible;
    }

    renderSourceSearchSummary(data, combinedQuery, sourceAssertions, sourceTags, includeSourceNeedsReview = false) {
        const panel = document.getElementById('source-search-summary');
        if (!panel) return;

        const normalTags = this.parseQueryChipTokens(combinedQuery || '');
        const sourceFilters = data?.source_filters || { source_assertions: [], source_tags: [] };
        const conceptExpansions = data?.source_concept_expansions || [];
        const conceptReviewHints = data?.source_concept_review_hints || [];
        const hasFilters = normalTags.length || sourceAssertions.length || sourceTags.length || conceptExpansions.length || conceptReviewHints.length;

        if (!hasFilters) {
            panel.classList.add('hidden');
            panel.innerHTML = '';
            return;
        }

        const chips = [];
        normalTags.forEach(tag => {
            chips.push({
                label: tag.label,
                param: 'q',
                value: tag.raw,
                className: 'normal-search-chip',
                marker: window.i18n.t('common.tags')
            });
        });
        (sourceFilters.source_assertions || []).forEach(chip => {
            chips.push({
                label: chip.display_name || chip.search_value,
                param: 'source_assertion',
                value: chip.search_value,
                className: 'source-search-chip',
                includeSourceNeedsReview: Boolean(chip.include_source_needs_review)
            });
        });
        (sourceFilters.source_tags || []).forEach(chip => {
            chips.push({
                label: chip.display_name || chip.search_value,
                param: 'source_tag',
                value: chip.search_value,
                className: 'source-search-chip',
            });
        });

        const removeUrl = (chip) => {
            const params = new URLSearchParams(window.location.search);
            if (chip.param === 'q') {
                const nextTags = normalTags.filter(tag => tag.raw !== chip.value);
                if (nextTags.length) params.set('q', nextTags.map(tag => tag.raw).join(' '));
                else params.delete('q');
            } else {
                const values = params.getAll(chip.param).filter(value => value !== chip.value);
                params.delete(chip.param);
                values.forEach(value => params.append(chip.param, value));
            }
            const remainingSourceAssertions = params.getAll('source_assertion');
            const needsReviewStillSelected = chips.some(candidate =>
                candidate.param === 'source_assertion'
                && candidate.includeSourceNeedsReview
                && remainingSourceAssertions.includes(candidate.value)
            );
            if (needsReviewStillSelected) {
                params.set('include_source_needs_review', '1');
            } else {
                params.delete('include_source_needs_review');
            }
            params.delete('page');
            const query = params.toString();
            return query ? `/?${query}` : '/';
        };

        const title = '当前条件';
        const note = '同时匹配以下条件，点选任一条件可移除。';
        const sourceConceptLabel = window.i18n.t('media.source_layer.source_concepts');
        const expansionLabel = window.i18n.t('media.source_layer.search_expansion_label');
        const reviewHintLabel = window.i18n.t('media.source_layer.needs_review_hint');
        const unconfirmed = window.i18n.t('media.source_layer.source_concept_unconfirmed');
        const aliasLabel = window.i18n.t('media.source_layer.matched_aliases');
        const providerLabel = window.i18n.t('media.source_layer.providers');
        const evidenceLabel = window.i18n.t('media.source_layer.evidence_count');

        const expansionHtml = conceptExpansions.length ? `
            <div class="source-concept-expansion-list">
                <div class="source-layer-eyebrow">${this.escapeHtml(expansionLabel === 'media.source_layer.search_expansion_label' ? 'SourceConcept expansion' : expansionLabel)}</div>
                ${conceptExpansions.map(concept => {
                    const matchedAliases = (concept.matched_aliases || []).map(alias => alias.display_name || alias.alias_value || alias.search_key).filter(Boolean);
                    const status = concept.status || 'unknown';
                    return `
                        <div class="source-concept-expansion-row">
                            <span class="tag source-chip source-concept-chip source-concept-search-chip">
                                <span class="source-chip-name">${this.escapeHtml(concept.display_name || concept.search_value || sourceConceptLabel)}</span>
                            </span>
                            <span class="source-concept-expansion-text">
                                ${this.escapeHtml(concept.negated ? '-' : '')}${this.escapeHtml(concept.term || '')}
                                -> ${this.escapeHtml(this.compactList(matchedAliases))}
                                · ${this.escapeHtml(status)} / ${this.escapeHtml(unconfirmed === 'media.source_layer.source_concept_unconfirmed' ? 'unconfirmed source-layer' : unconfirmed)}
                                · ${this.escapeHtml(providerLabel === 'media.source_layer.providers' ? 'Providers' : providerLabel)}: ${this.escapeHtml(this.compactList(concept.providers))}
                                · ${this.escapeHtml(evidenceLabel === 'media.source_layer.evidence_count' ? 'Evidence' : evidenceLabel)}: ${this.escapeHtml(concept.evidence_count ?? 0)}
                            </span>
                        </div>
                    `;
                }).join('')}
            </div>
        ` : '';

        const reviewHintHtml = conceptReviewHints.length ? `
            <div class="source-concept-review-hint">
                <div class="source-layer-eyebrow">${this.escapeHtml(reviewHintLabel === 'media.source_layer.needs_review_hint' ? 'Needs-review SourceConcept not expanded' : reviewHintLabel)}</div>
                ${conceptReviewHints.map(concept => `
                    <div class="source-concept-expansion-row">
                        <span class="tag source-chip source-chip-review source-concept-chip">
                            <span class="source-chip-name">${this.escapeHtml(concept.display_name || concept.search_value || sourceConceptLabel)}</span>
                        </span>
                        <span class="source-concept-expansion-text">
                            ${this.escapeHtml(concept.term || '')}
                            · ${this.escapeHtml(concept.status || 'needs_review')} / ${this.escapeHtml(unconfirmed === 'media.source_layer.source_concept_unconfirmed' ? 'unconfirmed source-layer' : unconfirmed)}
                        </span>
                    </div>
                `).join('')}
            </div>
        ` : '';

        panel.innerHTML = `
            <div class="flex items-start justify-between gap-3 mb-2">
                <div>
                    <div class="source-layer-eyebrow">${this.escapeHtml(title)}</div>
                    <div class="text-[11px] text-secondary">${this.escapeHtml(note)}</div>
                </div>
                <a href="/" class="text-[11px] text-secondary hover:text-primary">${this.escapeHtml(window.i18n.t('media.source_layer.clear_selected'))}</a>
            </div>
            <div class="tag-list">
                ${chips.map(chip => `
                    <a href="${removeUrl(chip)}" aria-label="移除 ${this.escapeHtml(chip.label)}" class="tag selected-search-chip ${chip.className}" title="${this.escapeHtml(window.i18n.t('media.source_layer.remove_selected'))}">
                        <span>${this.escapeHtml(chip.label)}</span>
                        <span class="selected-search-chip-x" aria-hidden="true">×</span>
                    </a>
                `).join('')}
            </div>
            ${expansionHtml}
            ${reviewHintHtml}
        `;
        panel.classList.remove('hidden');
    }
}

// Initialize
if (document.getElementById('gallery-grid')) {
    window.gallery = new Gallery();
}
