import {mkdir, copyFile} from 'node:fs/promises';
const publish = async (base,names) => {
  for (const file of names) await copyFile(base+'/'+file, 'public/'+file);
};
await mkdir('public/knowledge',{recursive:true});
await publish('portal',['knowledge/guide_qa.json','knowledge/water_qa.json','knowledge/practice_qa.json']);
await publish('portal',['index.html','guide.js','registration.js','guide.css','transfer.js','reviewdesk.css','reviewdesk.js','research_inbox.js','research_inbox.css','exhibits.js','workpaper.js','workpaper.css','portal.js','i18n.js','library.js','portal.css','showcase.js','showcase.css','materials.webp','milestones.js','leads.js','screen.js','materialfield.js','screenpdf.js','milestones.css','leads.css','screen.css','mark.svg','desk.css','desk.js','capital.js','capital.css','benchmark.js','benchmark.css','calibration.js','channels.js']);
await publish('web',['jszip.min.js','tesseract.min.js','pdf.min.mjs','pdf.worker.min.mjs','worker.min.js','tesseract-core-lstm.wasm.js','chi_sim.traineddata.gz','eng.traineddata.gz','PDFJS-LICENSE.txt','JSZIP-LICENSE.txt','OCR-CORE-LICENSE.txt','OCR-LICENSE.txt','worker.min.js.LICENSE.txt','tesseract.min.js.LICENSE.txt']);
