m=open('shots6main.js',encoding='utf8').read()
old="""  parts:[{dir:'c3course',a:0,from:0,tm:[[0,14.2],[5.0,18.3],[6.0,19.97],[11.2,21.1]]}],
  calls:[{t:6.1,end:11,box:[40,1314,700,175]}],"""
new="""  parts:[{dir:'c3course',a:0,from:0,tm:[[0,14.2],[3.0,17.3],[3.6,19.97],[5.4,20.6]]},{dir:'c3map',a:0,from:5.4,tm:[[5.4,9.0],[11.2,15.6]]}],
  taps:[[8.08,500,540],[10.5,400,460]],
  calls:[{t:3.7,end:5.3,box:[40,1314,700,175]},{t:6.5,end:8.0,box:[0,112,780,709]}],"""
assert old in m; m=m.replace(old,new)
open('shots6main.js','w',encoding='utf8').write(m); print('ok')
