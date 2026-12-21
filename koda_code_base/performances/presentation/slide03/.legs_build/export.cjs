const sharp=require('sharp'),fs=require('fs'),path=require('path');
const folder=__dirname,read=s=>path.join(folder,s),dir=path.resolve(folder,'../KODA_Leg_Poses');
const poses=['01_KODA_Wide_Stance','02_KODA_Crouch','03_KODA_High_Step'];
(async()=>{
const files=[0,1,2].map(i=>fs.readFileSync(read(i+'.rgba')));
const width=files[0].length/4/720===816?816:1632,height=width*15/17;
const raw={width,height,channels:4};
const row=sharp({create:{width:width*3,height,channels:4,background:{r:0,g:0,b:0,alpha:0}}}).composite(files.map((input,i)=>({input,raw,left:width*i,top:0})));
const png=await row.png().toBuffer();
await sharp(png).resize(1095).flatten({background:'white'}).toFile(read('preview.png'));
if(width===1632){
for(let i=0;i<3;i++)await sharp(files[i],{raw}).png().toFile(path.join(dir,poses[i]+'.png'));
fs.writeFileSync(path.join(dir,'KODA_Leg_Poses_Row.png'),png);
}
})().catch(err=>{console.error(err);process.exit(1)})
