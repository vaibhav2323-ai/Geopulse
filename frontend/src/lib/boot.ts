/** Every page waits for the first answer and the Overview for the second, so the browser asks for them together with the code instead of after it.
 *  Written by a script, and not as a tag: Next.js repeats the tag, and the repeated answer, from before the sign-in, was then shown after it. */
export const EARLY = `try{var f=function(h){var l=document.createElement("link");l.rel="preload";l.as="fetch";l.crossOrigin="anonymous";l.href=h;document.head.appendChild(l)};f("/api/auth/state");/^\\/overview\\/?$/.test(location.pathname)&&f("/api/overview")}catch(e){}`;
