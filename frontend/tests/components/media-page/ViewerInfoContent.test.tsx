import '../../_support/setupMediaCMS';
import React from 'react';
import { renderIntoContainer, act } from '../../_support/render';
import { click } from '../../_support/compD_dom';
import { MediaPageStore, PageStore } from '../../../src/static/js/utils/stores/';
import ViewerInfoContent from '../../../src/static/js/components/media-page/ViewerInfoContent';

jest.mock('../../../src/static/js/utils/stores/', () => require('../../_support/compD_storeMocks').mockStoresModule());
jest.mock('../../../src/static/js/utils/actions/', () => require('../../_support/compD_storeMocks').mockActionsModule());
jest.mock('../../../src/static/js/components/comments/Comments', () => ({
    __esModule: true,
    default: () => require('react').createElement('div', { className: 'mock-comments' }),
}));

const mediaStore = MediaPageStore as any;
const pageStore = PageStore as any;

const defaultProps = {
    description: 'A short description',
    author: { url: '/user/ada', thumb: '/thumbs/ada.jpg', name: 'Ada' },
    published: '2024-01-01T00:00:00Z',
};

function mockDescriptionHeights(fullHeight: number, collapsedHeight = 84) {
    jest.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
        if (this.classList.contains('media-content-description-inner')) {
            return fullHeight;
        }
        if (this.classList.contains('media-content-description')) {
            return this.classList.contains('is-collapsed') ? Math.min(collapsedHeight, fullHeight) : fullHeight;
        }
        return 0;
    });
}

describe('components/media-page', () => {
    describe('ViewerInfoContent', () => {
        beforeEach(() => {
            mediaStore.__reset({
                'media-tags': [],
                'media-categories': [],
                'media-summary': null,
            });
            pageStore.__reset({
                'config-media-item': { displayViews: false, displayAuthor: true, displayPublishDate: false },
                'config-enabled': { taxonomies: { tags: { enabled: true }, categories: { enabled: true } } },
                'config-options': { pages: { media: { categoriesWithTitle: false } } },
            });
        });

        afterEach(() => {
            jest.restoreAllMocks();
        });

        test('Hides the toggle for a short description', () => {
            mockDescriptionHeights(40);
            const { container, unmount } = renderIntoContainer(<ViewerInfoContent {...defaultProps} />);
            expect(container.querySelector('.media-content-description')?.textContent).toBe('A short description');
            expect(container.querySelector('.media-content-description')?.classList.contains('is-collapsed')).toBe(true);
            expect(container.querySelector('button.load-more')).toBeNull();
            unmount();
        });

        test('Collapses a long description and expands it on SHOW MORE', () => {
            mockDescriptionHeights(200);
            const { container, unmount } = renderIntoContainer(
                <ViewerInfoContent {...defaultProps} description={'Line\n'.repeat(20)} />
            );
            const description = container.querySelector('.media-content-description');
            const button = container.querySelector('button.load-more');
            expect(description?.classList.contains('is-collapsed')).toBe(true);
            expect(button?.textContent).toBe('SHOW MORE');
            click(button);
            expect(description?.classList.contains('is-collapsed')).toBe(false);
            expect(button?.textContent).toBe('SHOW LESS');
            click(button);
            expect(description?.classList.contains('is-collapsed')).toBe(true);
            expect(button?.textContent).toBe('SHOW MORE');
            unmount();
        });

        test('Keeps timestamp anchors in a collapsed description', () => {
            mockDescriptionHeights(200);
            const { container, unmount } = renderIntoContainer(
                <ViewerInfoContent {...defaultProps} description="Intro 1:23 and more text after the stamp" />
            );
            const stamp = container.querySelector('a.video-timestamp');
            expect(stamp?.textContent).toBe('1:23');
            expect(stamp?.getAttribute('data-timestamp')).toBe('83');
            expect(container.querySelector('.media-content-description')?.classList.contains('is-collapsed')).toBe(true);
            unmount();
        });

        test('Shows the API summary path when a summary is provided', () => {
            mediaStore.__set('media-summary', 'A short summary');
            const { container, unmount } = renderIntoContainer(
                <ViewerInfoContent {...defaultProps} description="The full description" />
            );
            expect(container.querySelector('.media-content-summary')?.textContent).toBe('A short summary');
            expect(container.querySelector('.media-content-description')).toBeNull();
            const button = container.querySelector('button.load-more');
            expect(button?.textContent).toBe('SHOW MORE');
            click(button);
            expect(container.querySelector('.media-content-description')?.textContent).toBe('The full description');
            expect(container.querySelector('.media-content-description')?.classList.contains('is-collapsed')).toBe(
                false
            );
            expect(button?.textContent).toBe('SHOW LESS');
            unmount();
        });

        test('Re-measures on window resize and removes listeners on unmount', () => {
            mockDescriptionHeights(40);
            const { container, unmount } = renderIntoContainer(
                <ViewerInfoContent {...defaultProps} description="A description that may overflow after resize" />
            );
            expect(container.querySelector('button.load-more')).toBeNull();
            mockDescriptionHeights(200);
            act(() => {
                pageStore.emit('window_resize');
            });
            expect(container.querySelector('button.load-more')?.textContent).toBe('SHOW MORE');
            expect(pageStore.listenerCount('window_resize')).toBe(1);
            unmount();
            expect(pageStore.listenerCount('window_resize')).toBe(0);
            expect(mediaStore.listenerCount('media_delete')).toBe(0);
            expect(mediaStore.listenerCount('media_delete_fail')).toBe(0);
        });
    });
});
