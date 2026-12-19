// v6 prep: logo intro, five chapter cards, end card (standalone 20 s)
IntroShot(0,2*BAR);
['curve','iris','curve','line','curve'].forEach((tn,i)=>{ChapterCard(2*BAR+i*BAR,i).tin=tn});
EndShot(7*BAR,20).tin='iris';
window.STRIPKEYS=[[0,0],[2*BAR,0],[7*BAR-0.3,1]];
window.STRIPVIS=t=>eo(P(t,2*BAR+0.2,2*BAR+0.6))*(1-eo(P(t,7*BAR-0.5,7*BAR-0.1)));
