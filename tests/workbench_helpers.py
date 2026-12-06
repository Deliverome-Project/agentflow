"""Shared gallery helpers for desktop workbench tests."""


def gallery_items(window):
    items = []
    window.update_gallery()
    for page in range(1, window.gallery_page.maximum() + 1):
        window.gallery_page.setValue(page)
        window.update_gallery()
        items.extend(window.gallery_axes.items())
    return items


def find_gallery(window, target):
    window.update_gallery()
    for page in range(1, window.gallery_page.maximum() + 1):
        window.gallery_page.setValue(page)
        window.update_gallery()
        for ax, value in window.gallery_axes.items():
            if value == target:
                return ax
    raise AssertionError(f"Missing plot: {target}")
