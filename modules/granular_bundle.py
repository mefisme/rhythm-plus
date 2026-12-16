"""Build-time DSP integration for the offline granular staging image.

Wrap the existing upload builders before they run: never add program words after
the core1 landing has already started execution. No legacy granular/mixer path.
"""
from contextlib import contextmanager,nullcontext
import os
import granular_core1_packing as PACK
import core0
import rhdsp1
import granular_layout as L
import granular_pool_candidate as P
import granular_inplace_candidate as I
import granular_snapshot_candidate as S
import granular_note_candidate as N
import granular_flow_candidate as F

INIT=0x2d00
FLAG,R0_SAVE=0x1fd8,0x1fd9
STOCK_WAIT=0x1a11


def clear(regions,tag):
    items=[]
    for index,region in enumerate(regions):
        space='y' if region.space=='shared' else region.space
        items += [f'move #>${region.start:x},r0',f'do #${region.words:x},${{{tag}_{index}:x}}',
                  f'move a,{space}:(r0)+',('label',f'{tag}_{index}')]
    return items


def init_code(pool_body, extra_private=()):
    # Reset clears only what core 1 can read before core 0's main loop; the stock
    # startup must not wait behind the full clear.
    items=[('label','init')]
    for k in range(8):items += [('words',[0x05f420|k,0xffffff])]
    items += ['clr a',*clear([r for r in L.REGIONS if r.core==-1],'shared'),f'move a,y:>${FLAG:x}',('jmp',0x100)]
    # First main-loop pass, after the stock wait: clear core 0's own regions once.
    private=[r for r in (*L.REGIONS,*extra_private) if r.core==0 and not FLAG<=r.start<r.end<=FLAG+2]
    items += [('label','first'),('jsr',STOCK_WAIT),f'move r0,y:>${R0_SAVE:x}',f'move y:>${FLAG:x},a','tst a',('jcc','ne','cleared'),
              'clr a',*clear(private,'private'),'move #>$1,a',f'move a1,y:>${FLAG:x}',
              ('label','cleared'),f'move y:>${R0_SAVE:x},r0',('jmp',pool_body)]
    words,labels=core0.asm_at(items,INIT)
    return words,labels


@contextmanager
def builders(cores=(0,1),packed=False,filter_dsp_probe=False,pitch_dsp_probe=False,ring_dsp_probe=False,scan_dsp_probe=False):
    original1,original0=rhdsp1.install,core0.install
    def core1(img,report,base,code,key,**kwargs):
        if 1 not in cores:return original1(img,report,base,code,key,**kwargs)
        assert key=='pitchmod' and rhdsp1.START+len(code)<=I.AT,(key,hex(rhdsp1.START+len(code)),hex(I.AT))
        count,stock=rhdsp1.words(img)
        segments=rhdsp1.parse([count,0]+stock)[0]+[('p',rhdsp1.START,list(code))]
        before={address+i:word for space,address,words in segments if space=='p' for i,word in enumerate(words)}
        stages={}
        native_end=rhdsp1.START+len(code)
        with PACK.placed(native_end) if packed else nullcontext():
            for name,module in (('route',I),('snapshot',S),('notes',N),('flow',F)):
                segments,stages[name]=module.patched(segments)
        end=max(address+len(words) for space,address,words in segments if space=='p')
        if ring_dsp_probe:
            import filter_cutoff, pitch_envelope_dsp, ring_mod_dsp
            pitch_origin=end+len(filter_cutoff.code(end)[0])
            ring_origin=pitch_origin+len(pitch_envelope_dsp.code(pitch_origin)[0])
            segments=ring_mod_dsp.before_source(segments,ring_origin,stages['route']['labels']['source'],report)
            if scan_dsp_probe:
                import scan_dsp
                scan_origin=ring_origin+report['ring_mod_before']['words']
                segments,scan_words=scan_dsp.hook(segments,scan_origin,report)
        after={address+i:word for space,address,words in segments if space=='p' for i,word in enumerate(words)}
        combined=[after.get(address,0) for address in range(rhdsp1.START,end)]
        for address,word in before.items():
            if address<rhdsp1.START and after[address]!=word:rhdsp1.patch_p(img,address,word,after[address])
        if filter_dsp_probe:
            import filter_cutoff
            assert kwargs.get('landing') is None
            combined += filter_cutoff.install_dsp(img,report,end)
        if pitch_dsp_probe:
            import pitch_envelope_dsp
            combined += pitch_envelope_dsp.install(img, report, rhdsp1.START + len(combined))
        if ring_dsp_probe:
            assert rhdsp1.START+len(combined)==ring_origin
            combined += next(words for space,address,words in segments if space=='p' and address==ring_origin)
            if scan_dsp_probe:
                assert rhdsp1.START+len(combined)==scan_origin
                combined += scan_words
        labels=original1(img,report,base,combined,key,**kwargs)
        start=stages['route']['labels']['source']
        report.setdefault('granular',{}).update(integration_version=1,core1_start=hex(start),core1_end=hex(end),core1_stages=stages,
            native_core1_words=len(code),core1_added_words=end-start,core1_packed=packed,
            core1_padding_words=end-native_end-sum(stage['words'] for stage in stages.values()))
        return labels
    def core0_upload(img,report,base,**kwargs):
        if 0 not in cores:return original0(img,report,base,**kwargs)
        assert kwargs.get('loader') and not kwargs.get('counter')
        _,_,native=core0.block_words(img)
        assert native[:2]==[0x0c0100,0] and native[0x228:0x22a]==[0x0bf080,0x1a11]
        stretch=None
        if os.environ.get('RH_STRETCH')=='1':
            import stretch_dsp,granular0 as G0,granular_route_candidate as R,granular_snapshot_candidate as S,granular_inplace_candidate as IPC
            words,st_labels=stretch_dsp.code(entry=dict(control=R.CONTROL,snapshot=S.SNAPSHOT,state=P.STATE,smp=G0.SMP,pages=G0.PAGES,
                pstride=G0.PSTRIDE,trk_buf=G0.TRK_BUF,route_key=R.KEY,audio_key=IPC.AUDIO_KEY,params=0x307c8,
                positions=S.SNAPSHOT+S.POSITION_OFFSET))
            stretch=(words,st_labels)
        segments,pool=P.code(host_mailbox=True,stretch_entry=stretch[1]['st_entry'] if stretch else None)
        assert P.AT+pool['words']<=INIT
        extras=[(address,words) for space,address,words in segments if space=='p']
        program={address+i:word for address,words in extras for i,word in enumerate(words)}
        wait=pool['labels']['after_wait']
        assert [program[wait],program[wait+1]]==[0x0bf080,STOCK_WAIT]
        ring_regions = ()
        if ring_dsp_probe:
            import ring_mod_dsp
            ring_segments = ring_mod_dsp.segment(native, report)
            assert all(not (address < other + len(data) and other < address + len(words))
                       for address, words in ring_segments for other, data in extras)
            extras += ring_segments
            ring_regions = (L.Region(0, 'y', ring_mod_dsp.STATE, 48, 'Ring Mod'),)
            assert all(not (a < other + len(data) and other < a + len(words))
                       for a, words in ring_segments for other, data in kwargs['segs'])
        if os.environ.get('RH_OVERDUB')=='1':
            import overdub_dsp as OD
            extras += OD.segments(native, FLAG, report, next(words for address, words in ring_segments if address == ring_mod_dsp.ORIGIN) if os.environ.get('RH_OVERDUB_TRACKS')=='1' else None)
            ring_regions += (L.Region(0, 'y', OD.ST, OD.RING+OD.LAG*OD.STRIDE-OD.ST, 'Overdub'),)
        initial,labels=init_code(wait+2,ring_regions)
        extras += [(INIT,initial),(0,[0x0af080,labels['init']]),(0x228,[0x0bf080,labels['first']])]
        idle=[]
        if os.environ.get('RH_C0IDLE')=='1':
            import c0idle
            idle,report['c0idle']=c0idle.segments(native)
        if stretch:
            import stretch_dsp
            idle=idle+[(stretch_dsp.AT,stretch[0])]
            report['stretch']=stretch_dsp.report(stretch[0],stretch[1])
        kwargs['segs']=list(kwargs['segs'])+extras+idle
        result=original0(img,report,base,**kwargs)
        report.setdefault('granular',{}).update(core0_segments=[dict(start=hex(address),words=len(words)) for address,words in extras if address>=0x1fed],
            pool=pool,init=hex(INIT),first_pass=hex(labels['first']),core0_initialized_regions=[region.owner for region in L.REGIONS if region.core in (-1,0)],
            regions=[dict(core=region.core,space=region.space,start=hex(region.start),words=region.words,owner=region.owner) for region in L.REGIONS],
            scope='DSP staging only; ARM transport/UI/project hooks not installed',shared_tail_hardware_proved=False)
        return result
    try:
        rhdsp1.install,core0.install=core1,core0_upload
        yield
    finally:rhdsp1.install,core0.install=original1,original0
