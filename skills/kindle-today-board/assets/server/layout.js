/* ES5: use the real iframe viewport, not a fixed Kindle screen estimate. */
(function () {
    function resizeChart(root) {
        var svg = root.querySelector('.price-chart');
        if (!svg) return;
        var box = svg.getBoundingClientRect(), sx = box.width / 520, sy = box.height / 190;
        if (!sx || !sy) return;
        var nodes = svg.querySelectorAll('line,rect,text,polyline');
        var attrs = ['x','x1','x2','width','y','y1','y2','height'];
        for (var i = 0; i < nodes.length; i++) {
            var node = nodes[i];
            if (!node.chartOriginal) {
                node.chartOriginal = {};
                for (var j = 0; j < attrs.length; j++) {
                    var value = node.getAttribute(attrs[j]);
                    if (value !== null) node.chartOriginal[attrs[j]] = parseFloat(value);
                }
                node.chartPoints = node.getAttribute('points');
            }
            for (var key in node.chartOriginal) {
                var scale = (key === 'width' || key.charAt(0) === 'x') ? sx : sy;
                node.setAttribute(key, node.chartOriginal[key] * scale);
            }
            if (node.chartPoints) {
                var points = node.chartPoints.split(' '), adjusted = [];
                for (var k = 0; k < points.length; k++) {
                    var pair = points[k].split(',');
                    adjusted.push((parseFloat(pair[0])*sx)+','+(parseFloat(pair[1])*sy));
                }
                node.setAttribute('points',adjusted.join(' '));
            }
        }
        // Match coordinates to pixels; font sizes and strokes remain unstretched.
        svg.setAttribute('viewBox','0 0 '+box.width+' '+box.height);
    }
    function fit() {
        var root = document.querySelector('.board-content');
        if (!root) return;
        root.className = root.className.replace(/\s+invest-slight\b/g, '').replace(/\s+invest-tighter\b/g, '').replace(/\s+invest-tight\b/g, '');
        resizeChart(root);
        var footer = root.querySelector('.invest-bottom');
        if (footer) footer.style.marginTop = '';
        var holdings = root.querySelector('.invest-holdings');
        if (holdings) holdings.style.height = '';
        var holdingRows = holdings ? holdings.querySelectorAll('.holding-table tbody tr') : [];
        for (var h = 0; h < holdingRows.length; h++) {
            for (var c = 0; c < holdingRows[h].cells.length; c++) {
                holdingRows[h].cells[c].style.height = '';
                holdingRows[h].cells[c].style.paddingTop = '';
                holdingRows[h].cells[c].style.paddingBottom = '';
            }
        }
        var grid = root.querySelector('.desk-grid') || root.querySelector('.scene-layout');
        var rows = root.querySelectorAll('.plan-row');
        var catalogRows = root.querySelectorAll('.catalog-row');
        var empty = root.querySelector('.empty-plan');
        var art = root.querySelector('.relax-image');
        var date = root.querySelector('.quiet-date');
        var i;
        var boxes = root.querySelectorAll('.module-box');
        function alignModules() {
            for (var j = 0; j < boxes.length; j++) {
                boxes[j].style.height = Math.max(0, boxes[j].parentNode.clientHeight - 1) + 'px';
            }
        }
        for (i = 0; i < boxes.length; i++) boxes[i].style.height = '';
        if (grid) grid.style.height = '';
        for (i = 0; i < rows.length; i++) {
            rows[i].style.paddingTop = '';
            rows[i].style.paddingBottom = '';
        }
        for (i = 0; i < catalogRows.length; i++) {
            catalogRows[i].style.paddingTop = '';
            catalogRows[i].style.paddingBottom = '';
        }
        if (empty) { empty.style.paddingTop = ''; empty.style.paddingBottom = ''; }
        if (art) art.style.height = '';
        if (date) { date.style.paddingTop = ''; date.style.paddingBottom = ''; }
        var documentHeight = document.documentElement.clientHeight;
        var windowHeight = window.innerHeight;
        // In the older Kindle iframe, documentElement.clientHeight can reflect
        // the laid-out document rather than the visible iframe. innerHeight is
        // the actual viewport; taking the smaller value leaves a blank band.
        var height = windowHeight || documentHeight;
        var rootBox = root.getBoundingClientRect();
        // Old WebKit DOMRect exposes top/bottom but may omit height/width.
        var spare = Math.floor(height - (rootBox.bottom - rootBox.top) - 8);
        // getBoundingClientRect uses screen pixels; style dimensions use CSS pixels.
        // PW2 scales its denser screen with body zoom, so convert before distributing space.
        var scale = root.offsetWidth ? (rootBox.right - rootBox.left) / root.offsetWidth : 1;
        if (!scale || !isFinite(scale)) scale = 1;
        var spareCss = Math.floor(spare / scale);
        // A stock detail has a chart whose height can absorb different Kindle
        // viewports. Fit it to the space that actually remains after the quote,
        // period buttons, position facts and bottom return button have laid out.
        var detailChart = root.querySelector('.quote-overview') &&
            (root.querySelector('.price-chart') || root.querySelector('.price-chart-empty'));
        if (footer && detailChart) {
            if (!detailChart.chartBaseRecorded) {
                detailChart.chartBaseHeight = detailChart.style.height;
                detailChart.chartBaseRecorded = true;
            }
            detailChart.style.removeProperty('height');
            if (detailChart.chartBaseHeight) detailChart.style.height = detailChart.chartBaseHeight;
            // Chromium SVG elements have no offsetHeight; Kindle WebKit may
            // expose it. The rendered rectangle works for both.
            var baseHeight = detailChart.offsetHeight || detailChart.getBoundingClientRect().height / scale;
            var room = (height - root.getBoundingClientRect().bottom - 24) / scale;
            // Let either screen use spare room, then remeasure to prevent scrolling.
            var maxHeight = 420;
            var fitted = Math.max(165, Math.min(maxHeight, Math.floor(baseHeight + room)));
            detailChart.style.setProperty('height', fitted + 'px', 'important');
            // Older Kindle WebKit can wrap one more line than desktop browsers.
            // Measure again after layout and keep the footer clear of the edge.
            var overflow = (root.getBoundingClientRect().bottom - height + 16) / scale;
            if (overflow > 0 && fitted > 165) {
                detailChart.style.setProperty('height', Math.max(165, Math.floor(fitted - overflow)) + 'px', 'important');
            }
            resizeChart(root);
            return;
        }
        // Fit the same investment list to both Kindle viewports. The shorter
        // screen gets tighter spacing; the taller one uses spare row height.
        if (holdings && holdings.className.indexOf('live-watch') >= 0) {
            if (spare < -8) root.className += ' invest-slight';
            if (root.getBoundingClientRect().bottom > height) root.className += ' invest-tight';
            if (root.getBoundingClientRect().bottom > height) root.className += ' invest-tighter';
            if (holdingRows.length) {
                var liveRoom = Math.floor((height - root.getBoundingClientRect().bottom - 12) / scale);
                var liveExtra = Math.min(80, Math.floor(liveRoom / holdingRows.length));
                if (liveExtra > 0) {
                    for (h = 0; h < holdingRows.length; h++) {
                        for (c = 0; c < holdingRows[h].cells.length; c++) {
                            // Also use the room left after compacting a short
                            // screen. Old WebKit can wrap less than Chromium,
                            // leaving a gap even when a compact class applies.
                            var cell = holdingRows[h].cells[c];
                            var computed = window.getComputedStyle ? window.getComputedStyle(cell, null) : cell.currentStyle;
                            var top = computed ? parseInt(computed.paddingTop, 10) : 9;
                            var bottom = computed ? parseInt(computed.paddingBottom, 10) : 9;
                            cell.style.paddingTop = ((isNaN(top) ? 9 : top) + Math.floor(liveExtra / 2)) + 'px';
                            cell.style.paddingBottom = ((isNaN(bottom) ? 9 : bottom) + Math.ceil(liveExtra / 2)) + 'px';
                        }
                    }
                    if (root.getBoundingClientRect().bottom > height - 4) {
                        for (h = 0; h < holdingRows.length; h++) {
                            for (c = 0; c < holdingRows[h].cells.length; c++) {
                                holdingRows[h].cells[c].style.paddingTop = '';
                                holdingRows[h].cells[c].style.paddingBottom = '';
                            }
                        }
                    }
                }
            }
            return;
        }
        if (holdings) {
            if (spare > 0 && holdingRows.length) {
                // Keep four holdings readable on old WebKit. Its table cells can
                // expand beyond the requested height after layout, so cap the
                // growth and place any remaining space above the footer.
                var extra = Math.min(24, Math.floor(spareCss / holdingRows.length));
                for (h = 0; h < holdingRows.length; h++) {
                    var rowHeight = holdingRows[h].offsetHeight + extra;
                    for (c = 0; c < holdingRows[h].cells.length; c++) {
                        holdingRows[h].cells[c].style.height = rowHeight + 'px';
                    }
                }
            }
            if (footer) {
                var room = height - footer.getBoundingClientRect().bottom - 8;
                if (room > 0) footer.style.marginTop = (10 + Math.floor(room / scale)) + 'px';
                if (root.getBoundingClientRect().bottom > height) {
                    footer.style.marginTop = '';
                    for (h = 0; h < holdingRows.length; h++) {
                        for (c = 0; c < holdingRows[h].cells.length; c++) holdingRows[h].cells[c].style.height = '';
                    }
                }
            }
            return;
        }
        if (footer) {
            footer.style.marginTop = (10 + Math.max(0, spareCss)) + 'px';
            return;
        }
        if (spare < 8) { alignModules(); return; }
        var target = null;
        if (grid) {
            grid.style.height = (grid.offsetHeight + spareCss) + 'px';
            target = grid;
        } else if (rows.length) {
            var padding = 7 + Math.floor(spareCss / (2 * rows.length));
            for (i = 0; i < rows.length; i++) {
                rows[i].style.paddingTop = padding + 'px';
                rows[i].style.paddingBottom = padding + 'px';
            }
        } else if (catalogRows.length) {
            var catalogPadding = Math.min(34, 4 + Math.floor(spareCss / (2 * catalogRows.length)));
            for (i = 0; i < catalogRows.length; i++) {
                catalogRows[i].style.paddingTop = catalogPadding + 'px';
                catalogRows[i].style.paddingBottom = catalogPadding + 'px';
            }
        } else if (empty) {
            empty.style.paddingTop = (22 + Math.floor(spareCss / 2)) + 'px';
            empty.style.paddingBottom = (22 + Math.floor(spareCss / 2)) + 'px';
            target = empty;
        } else if (art) {
            art.style.height = (art.offsetHeight + spareCss) + 'px';
            target = art;
        } else if (date) {
            date.style.paddingTop = (25 + Math.floor(spareCss / 2)) + 'px';
            date.style.paddingBottom = (10 + Math.floor(spareCss / 2)) + 'px';
            target = date;
        }
        // Never trade empty space for a scrollbar on old WebKit.
        if (root.getBoundingClientRect().height > height) {
            if (target) { target.style.height = ''; target.style.paddingTop = ''; target.style.paddingBottom = ''; }
            for (i = 0; i < rows.length; i++) { rows[i].style.paddingTop = ''; rows[i].style.paddingBottom = ''; }
            for (i = 0; i < catalogRows.length; i++) { catalogRows[i].style.paddingTop = ''; catalogRows[i].style.paddingBottom = ''; }
        }
        alignModules();
    }
    window.addEventListener('resize', fit, false);
    window.addEventListener('load', fit, false);
    fit();
}());
