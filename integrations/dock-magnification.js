// SPDX-License-Identifier: GPL-3.0-or-later

export function dockMagnification(centers, pointer, iconSize, peak) {
    const range = iconSize * 2.15;
    const scales = centers.map(center => {
        const distance = Math.abs(pointer - center);
        if (distance >= range)
            return 1;
        const weight = Math.cos(distance / range * Math.PI / 2);
        return 1 + (peak - 1) * weight ** 2;
    });
    const offsets = [];
    let extraWidth = 0;
    for (const scale of scales) {
        const growth = (scale - 1) * iconSize;
        offsets.push(extraWidth + growth / 2);
        extraWidth += growth;
    }
    return scales.map((scale, index) => ({
        scale,
        spread: offsets[index] - extraWidth / 2,
        lift: (scale - 1) * iconSize * 0.22,
    }));
}
