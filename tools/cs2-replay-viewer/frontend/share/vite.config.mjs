import {createHash} from 'node:crypto';
import {defineConfig} from 'vite';
import {fileURLToPath} from 'node:url';
import {readFileSync} from 'node:fs';
const here=path=>fileURLToPath(new URL(path,import.meta.url));
const lattice=process.env.ZEQUANT_SYNTHETIC==='2'?JSON.parse(readFileSync(here('../../share/paid/pin.json'),'utf8')):false;
const stage=!!lattice||process.env.ZEQUANT_SYNTHETIC==='1';
export default defineConfig({
  define:{
    __AQ_LOGO__:JSON.stringify(lattice?readFileSync(here('../../../../vodcoach/web/Aqviro-logo.png'),'base64'):''),
    __LATTICE__:JSON.stringify(lattice),__SYNTHETIC__:JSON.stringify(stage)},
  plugins:lattice?[{name:'synthetic-labels',transformIndexHtml:{order:'pre',handler(html){
    return html.replace('</head>','<link rel="stylesheet" href="./lattice.css"></head>')
      .replace('<body>',`<body data-boot="loading">
        <div id="boot" role="status"><strong>Aqviro</strong>
          <p id="pending" hidden>Загружаем интерфейс…</p>
          <p id="timeout" hidden>Интерфейс не запустился за 30 секунд.</p>
          <p>Если за 30 секунд меню не появится, закройте вкладку и откройте исходную ссылку заново. Не пересылайте адрес.</p>
          <noscript>Для запуска нужен JavaScript.</noscript>
        </div><div id="shell" hidden>`)
      .replace('</footer>', '</footer></div>')
      .replace('zequant · Просмотр матча','Aqviro · de_lattice')
      .replace('<strong>zequant</strong>','<strong>Aqviro</strong>')
      .replace('ПРОСМОТР МАТЧА','СИНТЕТИЧЕСКИЙ СТЕНД V2')
      .replace('позиции по DEM','синтетические позиции')
      .replace('Разрешаю передачу позиций и событий этого матча. По игре участников могут узнать.',
        'Подтверждаю загрузку синтетического теста. Настоящие повторы здесь запрещены.')
      .replace('Загрузка повтора и отдельной сцены может занять до 384 МиБ.',
        '24 синтетических раунда. Окна загружаются по мере просмотра.')
      .replace('accept=".zqr"','accept=".zq2"')
      .replace(/В desktop[^<]+/,'Только fixture.zq2 из комплекта стенда.');
  }}},{
    name:'lattice-integrity',
    // Hash the emitted bytes, including Vite's final URL substitutions.
    generateBundle:{order:'post',handler(_,bundle){
      const page=bundle['index.html'];
      const expected=new Set(['js','css']);
      page.source=page.source.replace(/(?:src|href)="\/(assets\/index-[\w-]+\.(js|css))"/g,(attr,path,ext)=>{
        const file=bundle[path];
        if(!expected.delete(ext)||!file)throw Error('Unexpected v2 asset: '+path);
        const bytes=file.type==='chunk'?file.code:file.source;
        return attr+' integrity="sha384-'+createHash('sha384').update(bytes).digest('base64')+'"';
      });
      if(expected.size)throw Error('Missing v2 entry script or stylesheet');
    }}
  }]:[],
  root:here('.'),publicDir:false,
  resolve:{
    alias:{'$lib':here('../../src/lib')},
    // Shared replay types can otherwise resolve a second copy outside frontend.
    dedupe:lattice?['@bufbuild/protobuf']:[]
  },
  build:{outDir:here(lattice?'../../share/paid/dist':stage?'../../share/stage-dist':'../../share/dist'),target:'es2022',emptyOutDir:true}
});
