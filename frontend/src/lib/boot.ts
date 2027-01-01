export const THEME = "geopulse.theme", SPEED = "geopulse.speed";
/** Runs before the page is drawn, so that a dark screen never flashes white. The same rules as above, as short as possible. */
export const BOOT = `try{var s=localStorage,n=navigator,t=s.getItem("${THEME}"),d=document.documentElement.dataset;d.theme=t=="dark"||!t&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";d.mode=s.getItem("${SPEED}")||((n.hardwareConcurrency||8)<=2||(n.deviceMemory||8)<=4||n.connection&&(n.connection.saveData||/2g|3g/.test(n.connection.effectiveType||""))?"light":"balanced")}catch(e){}`;
