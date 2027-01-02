export const THEME = "geopulse.theme", SPEED = "geopulse.speed";
/** Runs before the page is drawn, so that a dark screen never flashes white. The same rules as above, as short as possible. */
export const BOOT = `try{var s=localStorage,n=navigator,t=s.getItem("${THEME}"),d=document.documentElement.dataset;d.theme=t=="light"||t=="system"&&!matchMedia("(prefers-color-scheme: dark)").matches?"light":"dark";d.mode=s.getItem("${SPEED}")||((n.hardwareConcurrency||8)<=2||(n.deviceMemory||8)<=4||n.connection&&(n.connection.saveData||/2g|3g/.test(n.connection.effectiveType||""))?"light":"balanced")}catch(e){}`;
/** Every page waits for the first answer and the Overview for the second, so the browser asks for them together with the code instead of after it.
 *  Written by a script, and not as a tag: Next.js repeats the tag, and the repeated answer, from before the sign-in, was then shown after it. */
export const EARLY = `try{var f=function(h){var l=document.createElement("link");l.rel="preload";l.as="fetch";l.crossOrigin="anonymous";l.href=h;document.head.appendChild(l)};f("/api/auth/state");/^\\/overview\\/?$/.test(location.pathname)&&f("/api/overview")}catch(e){}`;
