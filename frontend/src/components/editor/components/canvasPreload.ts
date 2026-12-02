/** Preload the Excalidraw chunk so inserting a canvas feels instant. */
export const preloadCanvasBoard = (): Promise<unknown> => import('./ExcalidrawBoard.vue')
