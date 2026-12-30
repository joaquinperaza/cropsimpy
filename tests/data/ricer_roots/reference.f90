! Drivers for DSSAT-CSM 4.8.6.4. The three cases share a four-layer soil.
program rice_roots
  use ModuleDefs, only: nl, seasinit, integr, ControlType, SoilType, ResidueType
  use FloodModule, only: FloodNType
  implicit none
  type(ControlType) :: ctrl
  type(SoilType) :: soil
  type(ResidueType) :: sen
  type(FloodNType) :: water
  real :: sw(nl), st(nl), nh4(nl), no3(nl), rlv(nl), un4(nl), un3(nl), loss(nl)
  real :: rtwt, rtdep, sdepth, flood, grort, sumdtt, tanc, tcnp, tmnc, ranc, rcnp
  real :: xstage, agefac, ndef3, nfac, nstres, rootn, stovn, trnlos, cum, pdwi, pgrort
  character :: nit
  integer :: i, itrans, yrdoy
  soil%nlayr=4
  soil%dlayr(1:4)=[10.,25.,50.,35.]
  soil%ds(1:4)=[10.,35.,85.,120.]
  soil%ll=0.12
  soil%dul=0.32
  soil%wr(1:4)=[1.,.7,.5,.25]
  soil%kg2ppm(1:4)=[.8,.32,.22,.16]
  sw(1:4)=[.19,.15,.35,.3]
  st(1:4)=[24.,9.,27.,28.]
  no3(1:4)=[3.,1.,0.,45.]
  nh4(1:4)=[6.,.6,12.,8.]
  water%fldh4c=9.75
  water%fldn3c=2.4
  water%fldh4=.015
  water%fldn3=.01
  ctrl%dynamic=seasinit
  sdepth=5.
  itrans=3
  rtwt=.02
  nit='Y'
  call ri_rootgr(ctrl,14.7,0.,0.,nit,'Y',itrans,nh4,no3,75.,1.05,soil,0.,sw,.75,1985246,1985246,water,rtwt,rlv,rtdep,sdepth)
  call ri_nfacto(seasinit,.false.,.1,agefac,ndef3,nfac,nstres,rcnp,tanc,tcnp,tmnc)
  call ri_nuptak(seasinit,0.,nh4,no3,0.,0.,75.,.68,rcnp,rlv,rtwt,soil,st,3.,sw,tcnp,water,stovn,ranc,rootn,tanc, &
    loss,sen,trnlos,un4,un3,.18,cum)
  ctrl%dynamic=integr
  do i=1,8
    yrdoy=1985247
    itrans=1
    nit='Y'
    sumdtt=225.3
    flood=42.7
    grort=.42
    rtwt=.45
    rtdep=34.75
    rlv(1:4)=[1.27,.35,.23,.72]
    if(i==1.or.i==2) then
      yrdoy=1985246
      itrans=i+1
    end if
    if(i==3) grort=0.
    if(i==4) flood=0.
    if(i==5) nit='N'
    if(i==6) rtdep=119.9
    if(i==7) sw=.07
    if(i==8) then
      sw=.3
      rtdep=83.6
      soil%dlayr(1)=15.
    end if
    call ri_rootgr(ctrl,14.7,flood,grort,nit,'Y',itrans,nh4,no3,75.,1.05,soil,sumdtt,sw,.75,yrdoy,1985246,water,rtwt,rlv,rtdep,sdepth)
    print *, 'R',i,rtwt,rtdep,rlv(1:4)
  end do
  do i=0,40
    xstage=i*.23
    tanc=.022
    call ri_nfacto(integr,i/=3,xstage,agefac,ndef3,nfac,nstres,rcnp,tanc,tcnp,tmnc)
    print *, 'F',i,xstage,agefac,ndef3,nfac,nstres,rcnp,tanc,tcnp,tmnc
  end do
  soil%dlayr(1)=10.
  sw(1:4)=[.19,.15,.35,.3]
  tcnp=.028
  rtwt=.45
  do i=1,12
    sen%rese=0.
    sen%reswt=0.
    sen%reslig=0.
    flood=42.7
    water%fldh4c=9.75
    water%fldn3c=2.4
    rlv(1:4)=[1.27,.35,.23,.72]
    st(1:4)=[24.,9.,27.,28.]
    pdwi=.07
    pgrort=.042
    stovn=.076
    rootn=.0031
    if(i==2) st=8.
    if(i==3) flood=0.
    if(i==4) then
      water%fldh4c=500.
      water%fldn3c=600.
    end if
    if(i==5) rlv(1)=1.
    if(i==6) rlv(2)=.00099
    if(i==7) rlv(2)=.001
    if(i==8) stovn=.095
    if(i==9) then
      stovn=.095
      rootn=.01
    end if
    if(i==10) pdwi=5.
    if(i==11) rlv(1)=0.
    if(i==12) then
      rlv(1)=40.
      pdwi=8.
    end if
    call ri_nuptak(integr,flood,nh4,no3,pdwi,pgrort,75.,.68,rcnp,rlv,rtwt,soil,st,3.,sw,tcnp,water,stovn,ranc,rootn,tanc, &
       loss,sen,trnlos,un4,un3,.18,cum)
    print *, 'N',i,stovn,ranc,rootn,tanc,trnlos,cum,water%frnh4u,water%frno3u,un4(1:4),un3(1:4),loss(1:4), &
        sen%rese(1:4,1),sen%reswt(1:4),sen%reslig(1:4)
  end do
end program

! Skip just the formatted FileIO read. SDEPTH is already set in the driver.
subroutine ri_iprootgr(control, sdepth)
  use ModuleDefs, only: ControlType
  implicit none
  type(ControlType) :: control
  real :: sdepth
end subroutine
