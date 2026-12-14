from pathlib import Path
base=Path('../roundup-themes-20261213/atlas-hook-v2')
if not Path('assets').exists():Path('assets').symlink_to(base/'assets')
Path('scene.html').write_text((base/'scene.html').read_text())
s=(base/'scene.js').read_text().split('function evidence(')[0].replace('SOURCE HEADLINE · BOUGHT CARD','BOUGHT HEADLINE · SOURCE ABOVE')
s=s[:s.index('const pins=')]+'''function activeAt(s,code){let w=s.words.find(w=>({USA:['us','washington'],CHN:['chinese','china','chinas','beijing'],GBR:['uk'],JPN:['japanese'],AUS:['australian'],IND:['bengaluru']}[code]||[]).includes(w.word.toLowerCase().replace(/[^a-z]/g,'')));return w?.start??s.start+.18}
'''+s[s.index('function map('):]
s=s[:s.index(' const cityPins=')]+''' const list=s.country.map(code=>{let [lon,lat,label]={KOR:[128,36,'SOUTH KOREA'],JPN:[138,37,'JAPAN'],GBR:[-2,54,'UK'],FRA:[2,46,'FRANCE'],BEL:[4,50,'BELGIUM'],AUS:[134,-25,'AUSTRALIA'],IND:[80,22,'INDIA'],USA:[-98,38,'USA'],CHN:[101,35,'CHINA']}[code];return {lon,lat,code,label,countryData:true,detail:'COUNTRY',flag:''}});
'''+s[s.index(' if(showLabels)'):]
s=s.replace('let u=ease((t-s.start)/1.2)','let u=ease((t-s.start)/.85)').replace('let size=tall?25:23','let size=tall?25:24')
Path('scene.js').write_text(s)
