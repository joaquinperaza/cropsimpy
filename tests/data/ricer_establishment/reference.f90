! CERES-Rice routine checks. The initial values are those of DTSP8502, treatment 4.
program rice_establishment
  use ModuleDefs, only: seasinit, integr
  implicit none
  integer :: itrans, istage, yrplt, yrsow, yrnurse, yrsim, mode, i, j
  logical :: field, presow, tf_gro, ltrans
  character :: plme
  real :: p1, p1t, p8, p9, tage, atemp, sdepth, tbase, cdtt_tp, sdtt_tp, xst_tp
  real :: cumdtt, sumdtt, xstage, seedni, space, tplants, plants, pltpop, rowspc
  real :: grainn, npph, plph, rootn, stovn, rcnp, tanc, tcnp, tmnc, agefac, ndef3
  real :: nfac, nstres, rtwt, biomas, cumph, lai, lfwt, mlfwt, mpla, mstmwt
  real :: seedrv, stmwt, stovwt, tlfwt, tpla, trlos, carbo, tshock, tmax, dtt, sdwtpl
  do j=1,3
    do mode=1,2
      yrplt=1985246
      tage=25.
      atemp=25.
      tmax=32.5
      sdwtpl=0.
      if(j==2) then
        yrplt=1985190
        tage=15.
        tmax=25.
        sdwtpl=30.
      else if(j==3) then
        yrplt=1985190
        tage=10.
        tmax=27.
      end if
      yrsim=yrplt
      yrsow=yrplt
      presow=.true.
      plme='T'
      call RiceInit(plme,tage,yrsim,yrplt,yrsim,yrsow,field,itrans,presow,tf_gro)
      call gnurse(itrans,tage,yrplt,yrsim,yrsow,yrnurse)
      p1t=528.6
      p1=p1t
      tbase=9.
      sdepth=5.
      xstage=0.1
      istage=1
      ltrans=.false.
      cumdtt=0.
      dtt=0.
      carbo=1.
      call calcshk(seasinit,dtt,istage,'Y',itrans,ltrans,mode,p1,p1t,1.,tage,tmax,23.9,yrplt,yrsow,carbo,cumdtt,tshock)
      call trnspl_phenol(atemp,itrans,p1t,sdepth,tage,tbase,cdtt_tp,cumdtt,istage,p1,p8,p9,sdtt_tp,sumdtt,xstage,xst_tp)
      if(mod(yrplt,1000)>200) tage=tage+(mod(yrplt,1000)-200)
      ltrans=.true.
      plants=75.
      pltpop=25.
      plph=3.
      rowspc=.2
      grainn=0.
      rtwt=.001
      stovwt=.002
      tlfwt=0.
      tpla=.5
      call ri_nfacto(seasinit,field,xstage,agefac,ndef3,nfac,nstres,rcnp,tanc,tcnp,tmnc)
      rootn=.022*rtwt
      stovn=stovwt*tanc
      call plantinit(grainn,npph,plph,rootn,stovn,plants,pltpop,itrans,rowspc,seedni,space,tplants)
      call trnspl_grosub(integr,atemp,cdtt_tp,field,'Y',itrans,npph,p1t,0.,83.,plants,sdtt_tp,sdwtpl, &
           tage,tbase,tmax,tplants,xst_tp,agefac,biomas,cumph,istage,lai,lfwt,mlfwt,mpla,mstmwt,ndef3, &
           nfac,nstres,rcnp,rootn,rtwt,seedrv,stmwt,stovn,stovwt,tanc,tcnp,tlfwt,tmnc,tpla,trlos)
      do i=0,3
        dtt=18.
        cumdtt=cumdtt+dtt
        carbo=1.
        call calcshk(integr,dtt,istage,'Y',itrans,ltrans,mode,p1,p1t,1.,tage,tmax,23.9,yrplt+i,yrsow,carbo,cumdtt,tshock)
        print *,j,mode,i,plants,seedni,space,p1,p8,p9,sdtt_tp,xst_tp,tage,lai,lfwt,stmwt,rtwt,biomas,rootn,stovn,trlos,cumdtt,tshock,carbo
      end do
    end do
  end do
end program
! The original warning is tested separately. This driver writes only numerical fields.
subroutine warning(n,code,msg)
  implicit none
  integer :: n
  character(*) :: code,msg(*)
end subroutine
